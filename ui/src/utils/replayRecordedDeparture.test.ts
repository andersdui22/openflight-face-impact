import { describe, expect, it } from 'vitest';
import { savedDeparture, savedDepartureConfirmation } from './replayRecordedDeparture';

const hash = 'a'.repeat(64);
const recorded = {
  frames: [0, 1, 2, 3].map((index) => ({ index, original_export_frame_index: index + 40, sha256: hash })),
  automatic_shot: {
    replay_departure_bracket_indexes: [1, 2] as const,
    replay_confirmation_frame_index: 3,
  },
};

describe('saved automatic confirmation navigation', () => {
  it('uses the exact present receipt and retains source position in a cropped clip', () => {
    expect(savedDeparture(recorded)).toEqual([1, 2]);
    expect(savedDepartureConfirmation(recorded)).toEqual({
      index: 3,
      original_export_frame_index: 43,
      sha256: hash,
    });
  });

  it('keeps the saved departure hint usable but offers no jump when confirmation is cropped out', () => {
    const cropped = { ...recorded, frames: recorded.frames.slice(0, 3) };
    expect(savedDeparture(cropped)).toEqual([1, 2]);
    expect(savedDepartureConfirmation(cropped)).toBeUndefined();
  });

  it('does not imply confirmation for an invalid receipt or nonadjacent bracket', () => {
    expect(
      savedDepartureConfirmation({
        ...recorded,
        automatic_shot: { ...recorded.automatic_shot, replay_departure_bracket_indexes: [0, 2] },
      })
    ).toBeUndefined();
    expect(
      savedDepartureConfirmation({
        ...recorded,
        frames: [...recorded.frames.slice(0, 3), { index: 3, sha256: 'not-an-original-hash' }],
      })
    ).toBeUndefined();
    expect(
      savedDepartureConfirmation({
        ...recorded,
        automatic_shot: { ...recorded.automatic_shot, replay_confirmation_frame_index: 2 },
      })
    ).toBeUndefined();
  });
});
