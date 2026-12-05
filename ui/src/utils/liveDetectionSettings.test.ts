import { afterEach, expect, it, vi } from 'vitest';
import { defaultLiveDetection, liveDetectionKey, readLiveDetection, validLiveDetection } from './liveDetectionSettings';

afterEach(() => vi.unstubAllGlobals());

it('accepts only live detector bounds and keeps a stored configuration independent', () => {
  const values = { threshold: 0, minimum_area: 40, marker_threshold: 254 };
  const getItem = vi.fn(() => JSON.stringify({ ...values, previewGamma: 22 }));
  vi.stubGlobal('localStorage', { getItem });
  expect(readLiveDetection()).toEqual(values);
  expect(getItem).toHaveBeenCalledWith(liveDetectionKey);
  for (const bad of [
    false,
    null,
    [],
    {},
    { ...values, threshold: 255 },
    { ...values, threshold: 5.5 },
    { ...values, minimum_area: 24 },
    { ...values, marker_threshold: '100' },
  ]) {
    expect(validLiveDetection(bad)).toBe(false);
  }
  getItem.mockReturnValue('broken JSON');
  expect(readLiveDetection()).toEqual(defaultLiveDetection);
});
