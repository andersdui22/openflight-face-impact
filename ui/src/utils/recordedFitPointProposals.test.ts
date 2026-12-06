import { describe, expect, it } from 'vitest';
import { readFitPointProposals } from './recordedFitPointProposals';

const expected = {
  recordingId: 'original-clip',
  source: { index: 0, frame_sha256: 'a'.repeat(64) },
  target: { index: 1, frame_sha256: 'b'.repeat(64) },
  roles: ['surface-1', 'surface-2'],
  imageSize: [640, 480] as [number, number],
};
const candidate = {
  schema: 'openflight-recorded-surface-fit-proposal-v1',
  recording_id: expected.recordingId,
  source: expected.source,
  target: expected.target,
  evidence_class: 'suggested_correspondence_requires_review',
  physically_validated: false,
  observation_saved: false,
  proposals: [
    { landmark_id: 'surface-1', pixel_xy: [212, 193] },
    { landmark_id: 'surface-2', pixel_xy: null },
  ],
};

describe('recorded fit suggestions', () => {
  it('accepts a mixture of raw-pixel suggestions and explicit abstentions', () => {
    expect(readFitPointProposals(candidate, expected)).toEqual(candidate.proposals);
  });

  it('rejects stale frames, validation roles, duplicate roles and out-of-image points', () => {
    for (const bad of [
      { ...candidate, target: expected.source },
      { ...candidate, observation_saved: true },
      { ...candidate, proposals: [candidate.proposals[0], candidate.proposals[0]] },
      { ...candidate, proposals: [candidate.proposals[0], { landmark_id: 'check-2', pixel_xy: null }] },
      { ...candidate, proposals: [candidate.proposals[0], { landmark_id: 'surface-2', pixel_xy: [641, 1] }] },
    ])
      expect(() => readFitPointProposals(bad, expected)).toThrow();
  });
});
