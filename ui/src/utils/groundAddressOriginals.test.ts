import { describe, expect, it } from 'vitest';
import { nearestGroundAddressOriginals } from './groundAddressOriginals';

const frames = (values: string) => [...values].map((value) => ({ sha256: value.repeat(64) }));

describe('ground address originals', () => {
  it('finds an asymmetric triplet when a neighboring payload repeats', () => {
    expect(nearestGroundAddressOriginals(frames('abbcc'), 2, '')).toEqual([0, 2, 3]);
    expect(nearestGroundAddressOriginals(frames('abacd'), 2, '')).toEqual([1, 2, 3]);
  });

  it('does not use a prior board, malformed hashes or the same payload twice', () => {
    expect(nearestGroundAddressOriginals(frames('abbcc'), 2, 'a'.repeat(64))).toBeUndefined();
    expect(nearestGroundAddressOriginals(frames('abz'), 1, '')).toBeUndefined();
    expect(nearestGroundAddressOriginals(frames('ababa'), 2, '')).toBeUndefined();
  });

  it('keeps the original center and does not search beyond eight per side', () => {
    expect(nearestGroundAddressOriginals(frames('abbbbbbbbbc'), 9, '')).toBeUndefined();
    expect(nearestGroundAddressOriginals(frames('abc'), 0, '')).toBeUndefined();
    expect(nearestGroundAddressOriginals(frames('abc'), 2, '')).toBeUndefined();
  });
});
