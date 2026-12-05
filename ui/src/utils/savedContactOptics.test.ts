import { describe, expect, it } from 'vitest';
import { savedContactOptics } from './savedContactOptics';

const recording = {
  id: 'shot',
  mode: { width: 640, height: 480, numerator: 210, denominator: 1, pixel_format: 'NV12', format: 2 },
  identity: { opened: 'camera' },
};
const candidate = {
  schema: 'openflight-real-shot-calibration-candidate-v1',
  recording_id: 'board',
  camera_identity: 'camera',
  mode: { ...recording.mode },
  candidate_sha256: 'a'.repeat(64),
};

describe('saved optics for guided replay', () => {
  it('passes the compatible original candidate string, not a reconstruction', () => {
    const raw = JSON.stringify(candidate, null, 2) + '\n';
    expect(savedContactOptics(raw, recording)).toEqual({ raw, digest: candidate.candidate_sha256 });
  });

  it.each([
    { recording_id: 'shot' },
    { recording_id: '' },
    { camera_identity: 'other' },
    { mode: { ...recording.mode, numerator: 120 } },
    { mode: { ...recording.mode, extra: true } },
    { candidate_sha256: 'invalid' },
    { schema: 'marker-sidecar' },
  ])('does not use incompatible saved optics: %o', (change) => {
    expect(savedContactOptics(JSON.stringify({ ...candidate, ...change }), recording)).toBeNull();
  });

  it('ignores malformed JSON and a recording without an opened camera identity', () => {
    expect(savedContactOptics('not-json', recording)).toBeNull();
    expect(savedContactOptics(JSON.stringify(candidate), { ...recording, identity: undefined })).toBeNull();
  });
});
