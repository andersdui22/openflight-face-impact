import assert from 'node:assert/strict';
import { test } from 'node:test';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { createServer } from 'node:http';
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { armDesktopExitFallback, backendArguments, finishOwnedBackendBeforeQuit, resolveBackendExecutable, stopBackend, waitForBackendReady, probeBackendHealth, routeDesktopWindowClose } from './backendProcess.js';

test('ELP launcher keeps the backend in radar-free mode', () => {
  const ordinaryLaunch = backendArguments({});
  assert.ok(ordinaryLaunch.includes('--mock'));
  assert.deepEqual(backendArguments({ OPENFLIGHT_FACE_IMPACT_CAMERA: '1' }), ordinaryLaunch);
});

test('backend disabled by default', () => {
  assert.equal(resolveBackendExecutable({}), null);
});
test('relative executable rejected without invoking a shell', () => {
  assert.throws(
    () => resolveBackendExecutable({ OPENFLIGHT_BACKEND_EXECUTABLE: 'python' }),
    /existing absolute path/,
  );
});
test('missing absolute executable rejected', () => {
  const path = process.platform === 'win32' ? 'C:\\not-real\\backend.exe' : '/not-real/backend';
  assert.throws(
    () => resolveBackendExecutable({ OPENFLIGHT_BACKEND_EXECUTABLE: path }),
    /existing absolute path/,
  );
});
test('shutdown is safe when no backend started', async () => {
  assert.equal(await stopBackend(null), 'already-exited');
});

test('shutdown waits for an owned process to handle the parent pipe closing', async () => {
  const child = spawn(process.execPath, ['-e', "process.stdin.resume(); process.stdin.on('end', () => process.exit(0));"],
    { stdio: ['pipe', 'ignore', 'ignore'] });
  assert.equal(await stopBackend(child), 'graceful');
  assert.equal(child.exitCode, 0);
});

test('shutdown terminates an owned child that ignores the parent pipe', async () => {
  const child = spawn(process.execPath, ['-e', "setInterval(() => {}, 1000); process.stdout.write('ready');"],
    { stdio: ['pipe', 'pipe', 'ignore'] });
  try {
    await once(child.stdout, 'data');
    assert.equal(await stopBackend(child, { graceMs: 20 }), 'forced');
    assert.equal(child.signalCode, 'SIGKILL');
  } finally {
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGKILL');
  }
});


test('the first desktop quit proceeds if the owned backend actually exited', async () => {
  const child = spawn(process.execPath, ['-e', 'process.exit(0)'], { stdio: 'ignore' });
  await once(child, 'exit');
  const results = [];
  const completion = finishOwnedBackendBeforeQuit(child, {
    preventDefault: () => assert.fail('an exited backend must not block Electron quit'),
  }, {
    finalize: (result) => results.push(result),
    resume: () => assert.fail('do not reenter the original native quit'),
    stop: () => assert.fail('there is no child to stop'),
  });
  assert.equal(completion, null);
  assert.deepEqual(results, ['already-exited']);
});

test('a live owned backend prevents quit only until cleanup and a fresh loop turn', async () => {
  const child = { pid: 12345, exitCode: null, signalCode: null };
  const events = [];
  const { promise: resumed, resolve } = Promise.withResolvers();
  await finishOwnedBackendBeforeQuit(child, {
    preventDefault: () => events.push('prevent'),
  }, {
    stop: async (ownedChild) => {
      assert.equal(ownedChild, child);
      return 'graceful';
    },
    finalize: (result) => events.push(result),
    resume: (result) => {
      events.push('resume');
      resolve(result);
    },
  });
  assert.deepEqual(events, ['prevent', 'graceful']);
  assert.equal(await resumed, 'graceful');
  assert.deepEqual(events, ['prevent', 'graceful', 'resume']);
});

test('Windows can defer a terminal exit even when its owned backend is already gone', () => {
  const child = { pid: 12345, exitCode: 0, signalCode: null };
  const events = [];
  let deferred;
  assert.equal(finishOwnedBackendBeforeQuit(child, {
    preventDefault: () => events.push('prevent'),
  }, {
    deferDeadChild: true,
    finalize: (result) => events.push(result),
    resume: (result) => events.push(`resumed:${result}`),
    defer: (callback) => { deferred = callback; },
    stop: () => assert.fail('an exited process must not be stopped again'),
  }), null);
  assert.deepEqual(events, ['prevent', 'already-exited']);
  deferred();
  assert.deepEqual(events, ['prevent', 'already-exited', 'resumed:already-exited']);
});

test('readiness retries until backend is reachable', async () => {
  let calls = 0;
  const ready = await waitForBackendReady({
    probe: async () => ++calls === 3,
    attempts: 4,
    delayMs: 0,
  });
  assert.equal(ready, true);
  assert.equal(calls, 3);
});

for (const delay of [10_000, 20_000, 40_000]) {
  test(`accepts an owned backend becoming ready after ${delay / 1000} simulated seconds`, async () => {
    let ms = 0;
    const progress = [];
    assert.equal(await waitForBackendReady({
      now: () => ms, wait: async (time) => { ms += time; },
      probe: async () => ms >= delay, onProgress: (row) => progress.push(row),
    }), true);
    assert.equal(ms, delay);
    assert.equal(progress[0].timeoutMs, 60_000);
    assert.equal(progress.at(-1).elapsedMs, delay);
  });
}

test('a backend with no owned health response stops at a 60-second wall-clock deadline', async () => {
  let ms = 0;
  let lastProbe = 0;
  assert.equal(await waitForBackendReady({
    now: () => ms, wait: async (time) => { ms += time; },
    probe: async ({ timeoutMs }) => {
      lastProbe = timeoutMs;
      ms += timeoutMs;
      return false;
    },
  }), false);
  assert.equal(ms, 60_000);
  assert.ok(lastProbe > 0 && lastProbe <= 1000);
});

test('readiness stops when backend child has exited', async () => {
  let calls = 0;
  const ready = await waitForBackendReady({
    probe: async () => { calls += 1; return false; },
    isRunning: () => calls === 0,
    attempts: 4,
    delayMs: 0,
  });
  assert.equal(ready, false);
  assert.equal(calls, 1);
});

test('health probe rejects non-loopback targets', async () => {
  await assert.rejects(
    probeBackendHealth({ host: 'example.com' }),
    /loopback host/,
  );
});


test('health probe rejects a different endpoint', async () => {
  await assert.rejects(
    probeBackendHealth({ path: '/other' }),
    /Unexpected backend health path/,
  );
});


async function withHealthServer(reply, callback) {
  const server = createServer((_req, response) => {
    response.writeHead(reply.status ?? 200, { 'content-type': 'application/json' });
    response.end(JSON.stringify(reply.body));
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    return await callback(server.address().port);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
}

test('health accepts matching Face Impact service identity', async () => {
  const valid = {
    service: 'openflight-face-impact', protocol_version: 1,
    status: 'ready', camera_validated: false, desktop_instance: 'owned-backend',
  };
  await withHealthServer({ body: valid }, async (port) => {
    assert.equal(await probeBackendHealth({ port }), true);
    assert.equal(await probeBackendHealth({ port, instance: 'owned-backend' }), true);
    assert.equal(await probeBackendHealth({ port, instance: 'another-backend' }), false);
  });
});

test('health rejects unrelated local HTTP server and incompatible protocol', async () => {
  for (const body of [
    { service: 'unrelated', protocol_version: 1, status: 'ready', camera_validated: false },
    { service: 'openflight-face-impact', protocol_version: 2, status: 'ready', camera_validated: false },
    { service: 'openflight-face-impact', protocol_version: 1, status: 'ready', camera_validated: true },
  ]) {
    await withHealthServer({ body }, async (port) => {
      assert.equal(await probeBackendHealth({ port }), false);
    });
  }
});

test('health rejects server error even with matching JSON', async () => {
  await withHealthServer({
    status: 503,
    body: {
      service: 'openflight-face-impact', protocol_version: 1,
      status: 'ready', camera_validated: false,
    },
  }, async (port) => {
    assert.equal(await probeBackendHealth({ port }), false);
  });
});


test('bundled backend is discovered only when executable exists', () => {
  const root = mkdtempSync(join(tmpdir(), 'face-impact-backend-'));
  try {
    assert.equal(resolveBackendExecutable({}, root), null);
    const directory = join(root, 'backend');
    mkdirSync(directory);
    const executable = join(directory, 'OpenFlightFaceImpactBackend.exe');
    writeFileSync(executable, '');
    assert.equal(resolveBackendExecutable({}, root), executable);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('explicit backend executable overrides bundled candidate', () => {
  const root = mkdtempSync(join(tmpdir(), 'face-impact-backend-'));
  try {
    const directory = join(root, 'backend');
    mkdirSync(directory);
    writeFileSync(join(directory, 'OpenFlightFaceImpactBackend.exe'), '');
    const explicit = join(root, 'explicit.exe');
    writeFileSync(explicit, '');
    assert.equal(resolveBackendExecutable({
      OPENFLIGHT_BACKEND_EXECUTABLE: explicit,
    }, root), explicit);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('native window close starts one deferred app quit and does not intercept its resumed close', () => {
  const calls = [];
  let quitting = false;
  const close = routeDesktopWindowClose({
    isQuitting: () => quitting,
    quit: () => { calls.push('quit'); quitting = true; },
    defer: (callback) => calls.push(callback),
  });
  const event = { preventDefault: () => calls.push('prevent') };
  close(event);
  close(event);
  assert.deepEqual(calls.map((item) => typeof item === 'function' ? 'deferred' : item),
    ['prevent', 'deferred', 'prevent']);
  calls[1]();
  close(event);
  assert.equal(calls.at(-1), 'quit');
  assert.equal(calls.length, 4);
});

test('desktop exit fallback is referenced only after known backend completion', () => {
  const calls = [];
  let fire;
  const schedule = (callback, timeoutMs) => {
    calls.push(timeoutMs);
    fire = callback;
    return { unref: () => assert.fail('do not leave the fallback unreferenced during native teardown') };
  };
  const onDeadline = () => calls.push('exit');
  armDesktopExitFallback('timeout', { onDeadline, schedule });
  assert.deepEqual(calls, []);
  armDesktopExitFallback('graceful', { onDeadline, schedule });
  assert.deepEqual(calls, [5000]);
  fire();
  assert.deepEqual(calls, [5000, 'exit']);
});
