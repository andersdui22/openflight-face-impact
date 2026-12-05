import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { PassThrough, Writable } from 'node:stream';
import test from 'node:test';
import { armWindowsExitGuard } from './windowsExitGuard.js';

function fakeChild() {
  const child = new EventEmitter();
  const messages = [];
  child.stdout = new PassThrough();
  child.stdin = new Writable({ write(chunk, _encoding, done) { messages.push(String(chunk)); done(); } });
  child.unref = () => { child.unreferenced = true; };
  return { child, messages };
}

test('Windows exit guard receives this process and arms only after exact acknowledgement', async () => {
  const { child, messages } = fakeChild();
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
      return child;
    },
  });
  child.stdout.write('OPENFLIGHT_GUARD');
  assert.deepEqual(messages, []);
  child.stdout.write('_READY\r\n');
  assert.equal(await result, true);
  assert.deepEqual(messages, ['arm\n']);
  assert.equal(child.unreferenced, true);
});

test('an unacknowledged or unavailable guard is never armed', async () => {
  const { child, messages } = fakeChild();
  assert.equal(await armWindowsExitGuard({ launch: () => child, timeoutMs: 1 }), false);
  assert.equal(child.stdin.destroyed, true);
  assert.deepEqual(messages, []);
  assert.equal(await armWindowsExitGuard({ launch() { throw new Error('unavailable'); } }), false);
});
