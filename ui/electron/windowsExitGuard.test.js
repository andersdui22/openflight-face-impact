import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { existsSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { armWindowsExitGuard } from './windowsExitGuard.js';

function fakeChild() {
  const child = new EventEmitter();
  child.unref = () => { child.unreferenced = true; };
  return child;
}

test('Windows exit guard receives this process and arms only after exact acknowledgement', async () => {
  const child = fakeChild();
  let directory;
  const result = armWindowsExitGuard({
    imagePath: 'owned GUI', logPath: 'shutdown log',
    launch(exe, args, options) {
      assert.match(exe, /powershell\.exe$/);
      const command = Buffer.from(args.at(-1), 'base64').toString('utf16le');
      assert.match(command, /\$handle = \$parent.Handle/);
      assert.match(command, /TerminateProcess\(\$handle, 0\)/);
      assert.equal(options.env.OPENFLIGHT_EXIT_PARENT, String(process.pid));
      assert.equal(options.env.OPENFLIGHT_EXIT_IMAGE, 'owned GUI');
      assert.equal(options.env.OPENFLIGHT_EXIT_LOG, 'shutdown log');
      assert.ok(options.windowsHide && options.detached);
      directory = options.env.OPENFLIGHT_EXIT_HANDSHAKE;
      return child;
    },
  });
  try {
    assert.equal(existsSync(join(directory, 'arm')), false);
    writeFileSync(join(directory, 'ready'), 'ready');
    assert.equal(await result, true);
    assert.equal(existsSync(join(directory, 'arm')), true);
    assert.equal(child.unreferenced, true);
  } finally { rmSync(directory, { recursive: true, force: true }); }
});

test('an unacknowledged or unavailable guard is never armed', async () => {
  const child = fakeChild();
  let directory;
  assert.equal(await armWindowsExitGuard({
    launch(_exe, _args, options) { directory = options.env.OPENFLIGHT_EXIT_HANDSHAKE; return child; },
    timeoutMs: 1,
  }), false);
  assert.equal(existsSync(directory), false);
  assert.equal(await armWindowsExitGuard({ launch() { throw new Error('unavailable'); } }), false);
});
