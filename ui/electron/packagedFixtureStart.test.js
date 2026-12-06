import assert from 'node:assert/strict';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import { startPackagedCameraFixture } from './packagedFixtureStart.js';

const trustworthy = {
  enabled: true,
  state: 'running',
  identity: { opened: 'fixture:camera-setup-v1', backend: 'fixture', status: 'fixture_match' },
  delivered_size: [320, 200],
  capture_diagnostics: { buffer: { history_frames: 18 } },
};
const panelText = '320 × 200; fixture · fixture_match';
const visible = () => [{ width: 10, height: 10 }];

test('waits for the enabled control after preferred discovery and clicks it exactly once', async () => {
  let paused = 0;
  let clicks = 0;
  let calls = 0;
  const control = {
    textContent: 'Start or reconnect fixture',
    get disabled() { return paused < 2; },
    getClientRects: visible,
    click() {
      assert(!this.disabled);
      clicks++;
    },
  };
  const lookup = () => ({
    get textContent() { return clicks && calls >= 2 ? panelText : ''; },
    querySelectorAll: () => [control],
  });
  const result = await startPackagedCameraFixture({
    findSetup: lookup,
    readStatus: async () => ++calls > 1 ? trustworthy : { state: 'starting' },
    pause: async () => { paused++; },
    attempts: 5,
  });
  assert.equal(result, trustworthy);
  assert.equal(clicks, 1);
  assert.equal(calls, 3);
});

for (const [label, report] of [
  ['unowned fixture', { ...trustworthy, identity: { ...trustworthy.identity, opened: 'fixture:other' } }],
  ['wrong resolution', { ...trustworthy, delivered_size: [640, 480] }],
  ['no history', { ...trustworthy, capture_diagnostics: undefined }],
  ['missing backend', null],
]) {
  test('does not pass on renderer text alone: ' + label, async () => {
    const control = { textContent: 'Start or reconnect fixture', disabled: false, getClientRects: visible, click() {} };
    await assert.rejects(startPackagedCameraFixture({
      findSetup: () => ({ textContent: panelText, querySelectorAll: () => [control] }),
      readStatus: async () => report,
      pause: async () => {},
      attempts: 2,
    }), /did not deliver fixture frames.*backendState.*identityMatched.*historyFrames/);
  });
}

test('reports an inactive fixture button instead of silently consuming its click', async () => {
  const button = {
    textContent: 'Start or reconnect fixture', disabled: true, getClientRects: visible,
    click() { assert.fail('disabled start control was clicked'); },
  };
  await assert.rejects(startPackagedCameraFixture({
    findSetup: () => ({ textContent: '', querySelectorAll: () => [button] }),
    readStatus: async () => { assert.fail('camera has not been started'); },
    pause: async () => {},
    attempts: 2,
  }), /start control.*disabled/);
});

test('smoke helper needs no main-process bindings when serialized into renderer', async () => {
  const serialized = runInNewContext('(' + startPackagedCameraFixture.toString() + ')');
  let clicked = false;
  const control = {
    textContent: 'Start or reconnect fixture', disabled: false, getClientRects: visible,
    click() { clicked = true; },
  };
  const report = await serialized({
    findSetup: () => ({ textContent: panelText, querySelectorAll: () => [control] }),
    readStatus: async () => clicked ? trustworthy : null,
    pause: async () => {},
  });
  assert.equal(report, trustworthy);
});
