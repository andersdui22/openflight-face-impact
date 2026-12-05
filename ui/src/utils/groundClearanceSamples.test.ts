import { describe, expect, it } from 'vitest';
import { parseGroundClearanceSamples } from './groundClearanceSamples';

const first = { frame_index: 10, clearance_mm: 2, ball_relative_min_mm: -7, ball_relative_max_mm: -4 };
const last = { frame_index: 11, clearance_mm: -3, ball_relative_min_mm: 1, ball_relative_max_mm: 1 };

describe('ground model clearance sample provenance', () => {
  it('retains a valid interval and deliberately negative modeled clearance', () => {
    expect(parseGroundClearanceSamples([first, last])).toEqual([first, last]);
  });

  it('does not draw a nonconsecutive, inverted or nonfinite model sample', () => {
    for (const damaged of [
      undefined,
      [first],
      [first, { ...last, frame_index: 12 }],
      [first, { ...last, ball_relative_max_mm: -2 }],
      [first, { ...last, clearance_mm: Number.POSITIVE_INFINITY }],
    ]) {
      expect(parseGroundClearanceSamples(damaged)).toEqual([]);
    }
  });
});
