import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createServer } from 'node:http';
import { mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { loopbackBackendPortResponds, probeBackendHealth, recoverFailedStartup } from './backendProcess.js';
import { classifyBackendOutput, recordBackendStartup } from './backendStartupLog.js';

test('initial failed readiness cleans up the owned child before scheduling a retry', async () => {
  const events = [];
  const child = { pid: 72 };
  assert.equal(await recoverFailedStartup({
    child, stop: async (target) => {
      assert.equal(target, child);
      events.push('stopped');
      return 'graceful';
    },
    schedule: () => events.push('scheduled'),
  }), 'graceful');
  assert.deepEqual(events, ['stopped', 'scheduled']);
});

test('retry is not scheduled for a missing backend, a shutdown in progress, or cleanup timeout', async () => {
  const schedule = () => assert.fail('must not start another backend');
  assert.equal(await recoverFailedStartup({ child: null, schedule }), 'not-requested');
  const child = { pid: 72 };
  assert.equal(await recoverFailedStartup({
    child, stop: () => assert.fail('already quitting'), schedule, canRecover: () => false,
  }), 'not-requested');
  assert.equal(await recoverFailedStartup({ child, stop: async () => 'timeout', schedule }), 'timeout');
});

test('quitting while initial cleanup is in flight suppresses the deferred retry', async () => {
  let quitting = false;
  const outcome = await recoverFailedStartup({
    child: { pid: 72 },
    stop: async () => { quitting = true; return 'graceful'; },
    schedule: () => assert.fail('must not launch during quit'),
    canRecover: () => !quitting,
  });
  assert.equal(outcome, 'graceful');
});

test('incomplete loopback health response cannot extend startup readiness indefinitely', async () => {
  const server = createServer((_request, reply) => {
    reply.writeHead(200, { 'content-type': 'application/json' });
    reply.write('{"');
    const keepAlive = setInterval(() => reply.write(' '), 3);
    reply.on('close', () => clearInterval(keepAlive));
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    const port = server.address().port;
    assert.equal(await loopbackBackendPortResponds({ port }), true);
    assert.equal(await probeBackendHealth({ port, timeoutMs: 200, instance: 'owned' }), false);
  } finally {
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
  }
});

test('startup log is size-bounded JSON lines and only output categories are persisted', () => {
  const folder = mkdtempSync(join(tmpdir(), 'openflight-log-'));
  const path = join(folder, 'diagnostics', 'backend-startup.jsonl');
  try {
    const privateText = 'runtime-secret C:\\private\\file DLL load failed: not available';
    const categories = classifyBackendOutput(privateText);
    assert.deepEqual(categories, ['runtime-library-error']);
    for (let i = 0; i < 1000; i++) recordBackendStartup(path, 'backend-output', { category: categories[0] });
    assert.ok(statSync(path).size <= 64 * 1024);
    const report = readFileSync(path, 'utf8');
    assert.doesNotMatch(report, /runtime-secret|private/);
    const rows = report.trim().split('\n').map((line) => JSON.parse(line));
    assert.ok(rows.length < 1000 && rows.length > 200);
    assert.ok(rows.every((row) => row.category === 'runtime-library-error'));
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});
