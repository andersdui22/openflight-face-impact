import { describe, expect, it } from 'vitest';
import { readSurfaceDraft, writeSurfaceDraft } from './surfaceReviewDraft';

const frame = {
  index: 0,
  frame_sha256: 'a'.repeat(64),
  board_pixels_px: [[1, 2]] as [number, number][],
  marker_pixels_px: { toe: [3, 5] as [number, number] },
};
const value = {
  version: 1 as const,
  observations: { fit_views: [frame], validation_views: [] },
  plan: null,
  surface: 'curved',
  hand: 'right',
  span: '35',
};

describe('separate local surface draft', () => {
  it('restores observations and shape inputs but never confirmations or the result', () => {
    const data = new Map<string, string>([['unrelated-user-setting', 'unchanged']]);
    const storage = {
      setItem: (key: string, raw: string) => {
        data.set(key, raw);
      },
      getItem: (key: string) => data.get(key) ?? null,
    };
    const previous = { ...value, scaleIndependent: true, confirmedFace: true, result: { physical: true } };
    expect(writeSurfaceDraft(storage, 'clip+optics-a', previous)).toBe(true);
    expect(readSurfaceDraft(storage, 'clip+optics-a', new Set(['toe']))).toEqual(value);
    expect(readSurfaceDraft(storage, 'clip+optics-b', new Set(['toe']))).toBeNull();
    expect(readSurfaceDraft(storage, 'clip+optics-a', new Set(['other']))).toBeNull();
    expect(data.get('unrelated-user-setting')).toBe('unchanged');
  });
  it('does not trust repeated evidence or a failure to write local storage', () => {
    expect(
      readSurfaceDraft(
        {
          getItem: () => JSON.stringify({ ...value, observations: { fit_views: [frame], validation_views: [frame] } }),
        },
        'clip',
        new Set(['toe'])
      )
    ).toBeNull();
    expect(
      writeSurfaceDraft(
        {
          setItem: () => {
            throw new Error('full');
          },
        },
        'clip',
        value
      )
    ).toBe(false);
  });
});
