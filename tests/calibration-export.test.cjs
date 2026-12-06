'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const {join} = require('node:path');
const {createHash} = require('node:crypto');
const {selectedStorage, sourceCandidates, saveFitEvidence, bagKey} = require('../scripts/calibration-export/storage.cjs');

const mode = {width: 640, height: 480, pixel_format: 'NV12'};
const sha = (data) => createHash('sha256').update(data).digest('hex');
const original = Buffer.from([1, 2, 3, 4, 5, 6, 8, 8, 8]);
const part = (i) => sha(original.subarray(i * 3, i * 3 + 3));
const candidate = {
  schema: 'openflight-real-shot-calibration-candidate-v1', camera_identity: 'elp', recording_id: 'board', mode,
  optics: {camera_matrix: [[654,0,320],[0,645,240],[0,0,1]], distortion: [0.1,0,0,0,0]},
  fit_images: [{index: 0, sha256: part(0)}], validation_images: [{index: 2, sha256: part(2)}],
};
const bag = {players: [{id: 'p', name: 'F', secret: 'private'}], profiles: [
  {club: '8 iron', mode, reference_px: [[1,2],[5,4],[6,9],[7,10]], calibration_json: JSON.stringify(candidate),
    retained_live_measurements: {ball_radius_mm: 20.25}, notCalibration: 'private'},
]};

test('exports exact optics strings and geometry from named and legacy profile data only', () => {
  const values = selectedStorage([
    [bagKey, JSON.stringify(bag)],
    ['openflight.face-impact.camera-identity.restore.v1', '{ "identity": "elp" }'],
    ['openflight.face-impact.camera-identity.profile.elp', '{ "exposure": -6 }'],
    ['openflight.face-impact.active-player.v2', 'guest'],
    ['cookies', 'secret'], ['openflight.face-impact.fake-password', 'secret'],
  ]);
  assert.equal(Object.keys(values).length, 3);
  assert.equal(sourceCandidates(values).length, 1);
  assert.equal(values[bagKey].profiles[0].calibration_json, JSON.stringify(candidate));
  assert.deepEqual(values[bagKey].profiles[0].retained_live_measurements, {ball_radius_mm: 20.25});
  assert.equal(JSON.stringify(values).includes('private'), false);
  assert.deepEqual(sourceCandidates(selectedStorage([[bagKey, '{malformed']])), []);
  assert.deepEqual(sourceCandidates({[bagKey]: {profiles: [{calibration_json: JSON.stringify(
    {...candidate, recording_id: '../other'},
  )}]}}), []);
  const legacy = selectedStorage([['openflight.face-impact.club-marker-profiles.v1',
    JSON.stringify(bag.profiles)]]);
  assert.deepEqual(sourceCandidates(legacy), [candidate]);
});

test('export reads verified fit and validation frames only, retains provenance and never edits originals', (t) => {
  const tmp = fs.mkdtempSync(join(os.tmpdir(), 'export-fixture-'));
  t.after(() => fs.rmSync(tmp, {recursive: true, force: true}));
  const root = join(tmp, 'recordings');
  const clip = join(root, 'board');
  fs.mkdirSync(clip, {recursive: true});
  const manifest = {schema: 'openflight-continuous-v1', id: 'board', mode, identity: {opened: 'elp'}};
  const source = {
    'recording.json': JSON.stringify({...manifest, capture_purpose: 'optics_checkerboard', ignored: 'unrelated'}),
    'frames.jsonl': [0,1,2].map((i) => JSON.stringify(
      {index: i, offset: i * 3, size: 3, sha256: part(i), host_timestamp_ns: 7},
    )).join('\n') + '\n',
    'frames.bin': original,
  };
  for (const [file, bytes] of Object.entries(source)) fs.writeFileSync(join(clip, file), bytes);
  const out = join(tmp, 'out');
  assert.equal(saveFitEvidence(root, candidate, out), 2);
  assert.deepEqual(fs.readdirSync(out).sort(), ['frame-0.raw', 'frame-2.raw', 'frames.json']);
  assert.equal(sha(fs.readFileSync(join(out, 'frame-2.raw'))), part(2));
  assert.equal(JSON.parse(fs.readFileSync(join(out, 'frames.json'))).source.ignored, undefined);
  for (const [file, bytes] of Object.entries(source)) assert.equal(sha(fs.readFileSync(join(clip, file))), sha(bytes));
  assert.equal(saveFitEvidence(root, {...candidate, camera_identity: 'wrong'}, join(tmp, 'other')), null);
  const corrupt = Buffer.from(original); corrupt[8] = 9;
  fs.writeFileSync(join(clip, 'frames.bin'), corrupt);
  assert.equal(saveFitEvidence(root, candidate, join(tmp, 'other')), null);
  assert.equal(fs.existsSync(join(tmp, 'other')), false);
  fs.writeFileSync(join(clip, 'recording.json'), JSON.stringify({...manifest, capture_purpose: 'automatic_shot_window'}));
  assert.equal(saveFitEvidence(root, candidate, join(tmp, 'shot')), null);
});
