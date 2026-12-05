// Last resort after this instance's owned backend has exited. The retained
// Windows process handle identifies this exact GUI even if a PID is reused.
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export function armWindowsExitGuard({ guardPath, imagePath, logPath, onFailure = () => {}, launch = spawn, timeoutMs = 3500 }) {
  return new Promise((resolve) => {
    let child;
    let handshake;
    try {
      handshake = mkdtempSync(join(tmpdir(), 'openflight-close-'));
      child = launch(guardPath, [String(process.pid), imagePath, logPath, handshake], {
        stdio: 'ignore', detached: true, windowsHide: true,
      });
    } catch (error) {
      if (handshake) rmSync(handshake, { recursive: true, force: true });
      onFailure(String(error));
      resolve(false);
      return;
    }
    let settled = false;
    const finish = (ok) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      clearInterval(poll);
      if (!ok) {
        rmSync(handshake, { recursive: true, force: true });
      }
      child.unref();
      resolve(ok);
    };
    const timer = setTimeout(() => finish(false), timeoutMs);
    const poll = setInterval(() => {
      if (!existsSync(join(handshake, 'ready'))) return;
      try {
        writeFileSync(join(handshake, 'arm'), 'arm', { flag: 'wx' });
        finish(true);
      } catch {
        finish(false);
      }
    }, 25);
    child.once('error', (error) => { if (!settled) onFailure(String(error)); finish(false); });
    child.once('close', (code) => {
      if (!settled) onFailure(`Native exit guard ended before acknowledgement (status ${code})`);
      finish(false);
    });
  });
}
