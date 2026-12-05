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
    guardPath: 'bundled native guard', imagePath: 'owned GUI', logPath: 'shutdown log',
    launch(exe, args, options) {
      assert.equal(exe, 'bundled native guard');
      assert.deepEqual(args.slice(0, 3), [String(process.pid), 'owned GUI', 'shutdown log']);
      assert.ok(options.windowsHide && options.detached);
      directory = args[3];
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
    launch(_exe, args) { directory = args[3]; return child; },
    timeoutMs: 1,
  }), false);
  assert.equal(existsSync(directory), false);
  assert.equal(await armWindowsExitGuard({ launch() { throw new Error('unavailable'); } }), false);
});
