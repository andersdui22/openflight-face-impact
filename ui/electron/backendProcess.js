// Opt-in Windows backend lifecycle. Never spawn an implicit shell command.
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { isAbsolute, join } from 'node:path';
import { request } from 'node:http';
import { createConnection } from 'node:net';
import { randomUUID } from 'node:crypto';

export function resolveBackendExecutable(env = process.env, resourcesPath = null) {
  const explicit = env.OPENFLIGHT_BACKEND_EXECUTABLE;
  const bundled = resourcesPath ? join(resourcesPath, 'backend', 'OpenFlightFaceImpactBackend.exe') : null;
  const candidate = explicit || (bundled && existsSync(bundled) ? bundled : null);
  if (!candidate) return null;
  if (!isAbsolute(candidate) || !existsSync(candidate)) {
    throw new Error('Backend executable must be an existing absolute path');
  }
  return candidate;
}

export function backendArguments() {
  // --mock disables the inherited radar, not the desktop Media Foundation camera.
  return ['--mock', '--host', '127.0.0.1', '--web-port', '8080', '--no-logging'];
}

export function startBackend(executable, options = {}) {
  if (!executable) return null;
  const instance = randomUUID();
  const child = spawn(executable, backendArguments(), {
    cwd: options.cwd,
    windowsHide: true,
    shell: false,
    env: { ...process.env, PYTHONUNBUFFERED: '1', OPENFLIGHT_DESKTOP_INSTANCE: instance, OPENFLIGHT_PHYSICAL_CAMERA_TOKEN: options.cameraToken ?? '' },
    stdio: ['pipe', options.onOutput ? 'pipe' : 'ignore', options.onOutput ? 'pipe' : 'ignore'],
  });
  child.openFlightInstance = instance;
  if (options.onOutput) {
    for (const stream of [child.stdout, child.stderr]) {
      stream.setEncoding('utf8');
      stream.on('data', options.onOutput);
    }
  }
  // The pipe can close when a child exits during startup.
  child.stdin.on('error', () => {});
  child.on('error', (error) => {
    options.onError?.(error);
  });
  return child;
}

function hasExited(child) {
  return !child?.pid || child.exitCode !== null || child.signalCode !== null;
}

function waitForExit(child, timeoutMs) {
  if (hasExited(child)) return Promise.resolve(true);
  return new Promise((resolve) => {
    const finish = (exited) => {
      clearTimeout(timer);
      child.removeListener('exit', onExit);
      resolve(exited);
    };
    const onExit = () => finish(true);
    const timer = setTimeout(() => finish(false), timeoutMs);
    child.once('exit', onExit);
  });
}

export async function stopBackend(child, { graceMs = 4500, forceMs = 2500 } = {}) {
  if (hasExited(child)) return 'already-exited';
  const gracefulExit = waitForExit(child, graceMs);
  child.stdin?.end();
  if (await gracefulExit) return 'graceful';
  const forcedExit = waitForExit(child, forceMs);
  if (!hasExited(child)) child.kill('SIGKILL');
  return (await forcedExit) ? 'forced' : 'timeout';
}

// A native close can tear down the last window before Electron enters its
// application quit sequence. Start that sequence on a fresh native turn.
export function routeDesktopWindowClose({ isQuitting, quit, defer = setImmediate }) {
  let scheduled = false;
  return (event) => {
    if (isQuitting()) return;
    event.preventDefault();
    if (scheduled) return;
    scheduled = true;
    defer(() => {
      scheduled = false;
      if (!isQuitting()) quit();
    });
  };
}

// A stalled Chromium teardown must not leave the desktop process alive
// once its owned backend and local camera handle have already been released.
export function armDesktopExitFallback(outcome, { onDeadline, schedule = setTimeout }) {
  if (!['graceful', 'forced', 'already-exited'].includes(outcome)) return;
  // Keep the timeout referenced until the explicit Windows exit takes over.
  schedule(onDeadline, 5000);
}

// Electron ignores app.quit() reentered before its previous before-quit
// decision is unwound. A dead child has nothing to wait for; let the first
// quit proceed. If the owner was alive, resume on a later native loop turn.
export function finishOwnedBackendBeforeQuit(child, event, {
  finalize, resume, stop = stopBackend, defer = setImmediate, deferDeadChild = false,
}) {
  if (hasExited(child)) {
    if (deferDeadChild) event.preventDefault();
    finalize('already-exited');
    if (deferDeadChild) defer(() => resume('already-exited'));
    return null;
  }
  event.preventDefault();
  return stop(child).then((outcome) => {
    finalize(outcome);
    defer(() => resume(outcome));
  });
}

export async function recoverFailedStartup({ child, stop = stopBackend, schedule, canRecover = () => true }) {
  if (!child || !canRecover()) return 'not-requested';
  const outcome = await stop(child);
  if (outcome !== 'timeout' && canRecover()) schedule();
  return outcome;
}

export function loopbackBackendPortResponds({ port = 8080, timeoutMs = 400 } = {}) {
  return new Promise((resolve) => {
    const socket = createConnection({ host: '127.0.0.1', port });
    const finish = (result) => {
      clearTimeout(timer);
      socket.destroy();
      resolve(result);
    };
    const timer = setTimeout(() => finish(false), timeoutMs);
    socket.once('connect', () => finish(true));
    socket.once('error', () => finish(false));
  });
}


export function probeBackendHealth({
  host = '127.0.0.1', port = 8080,
  path = '/api/face-impact/health', timeoutMs = 1000, instance,
} = {}) {
  if (host !== '127.0.0.1' && host !== 'localhost') {
    return Promise.reject(new Error('Backend health probe requires loopback host'));
  }
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    return Promise.reject(new Error('Invalid backend port'));
  }
  if (path !== '/api/face-impact/health') {
    return Promise.reject(new Error('Unexpected backend health path'));
  }
  return new Promise((resolve) => {
    const finish = (ready) => {
      clearTimeout(timer);
      resolve(ready);
    };
    const req = request({ hostname: host, port, path, method: 'GET' }, (response) => {
      let body = '';
      response.setEncoding('utf8');
      response.on('data', (chunk) => {
        body += chunk;
        if (body.length > 4096) {
          finish(false);
          req.destroy();
        }
      });
      response.on('error', () => finish(false));
      response.on('aborted', () => finish(false));
      response.on('end', () => {
        try {
          const data = JSON.parse(body);
          finish(response.statusCode === 200 &&
            data.service === 'openflight-face-impact' &&
            data.protocol_version === 1 && data.status === 'ready' &&
            data.camera_validated === false && (instance === undefined || data.desktop_instance === instance));
        } catch {
          finish(false);
        }
      });
    });
    const timer = setTimeout(() => {
      finish(false);
      req.destroy();
    }, timeoutMs);
    req.on('error', () => finish(false));
    req.end();
  });
}

export const backendReadyTimeoutMs = 60_000;

export async function waitForBackendReady({
  probe = probeBackendHealth, attempts, delayMs = 250, timeoutMs = backendReadyTimeoutMs,
  isRunning = () => true, now = () => performance.now(),
  wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms)), onProgress,
} = {}) {
  if (attempts !== undefined && (!Number.isInteger(attempts) || attempts < 1 || attempts > 240)) {
    throw new Error('Invalid readiness attempt budget');
  }
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0 || !Number.isFinite(delayMs) || delayMs < 0) {
    throw new Error('Invalid backend readiness deadline');
  }
  const start = now();
  for (let attempt = 1; attempts === undefined || attempt <= attempts; attempt++) {
    const elapsedMs = Math.max(0, now() - start);
    const remaining = timeoutMs - elapsedMs;
    if (!isRunning() || remaining <= 0) return false;
    onProgress?.({ attempt, elapsedMs: Math.round(elapsedMs), timeoutMs });
    if (await probe({ timeoutMs: Math.min(1000, Math.ceil(remaining)) })) {
      return isRunning() && now() - start <= timeoutMs;
    }
    const waitMs = Math.min(delayMs, timeoutMs - (now() - start));
    if (waitMs <= 0 && delayMs > 0) return false;
    if (attempts === undefined || attempt < attempts) await wait(waitMs);
  }
  return false;
}
