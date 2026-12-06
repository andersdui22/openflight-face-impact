import { describe, expect, it } from 'vitest';
import { isSurfacePreview } from './recordedSurfacePreview';

describe('recorded surface preview', () => {
  const wire = {
    outline_xy: [
      [-40, -25],
      [40, -25],
      [40, 25],
      [-40, 25],
    ],
    fit_xy: Array.from({ length: 8 }, (_, i) => [5 * i, 12]),
    check_xy: [
      [-19, -11],
      [19, 9],
      [-22, 16],
      [22, -16],
    ],
  };
  it('requires each separately typed group of finite 2D observations', () => {
    expect(isSurfacePreview(wire)).toBe(true);
    expect(isSurfacePreview({ ...wire, outline_xy: wire.outline_xy.slice(0, -1) })).toBe(false);
    expect(isSurfacePreview({ ...wire, fit_xy: wire.fit_xy.slice(0, -1) })).toBe(false);
    expect(isSurfacePreview({ ...wire, check_xy: [[NaN, 1], ...wire.check_xy.slice(1)] })).toBe(false);
  });
});
