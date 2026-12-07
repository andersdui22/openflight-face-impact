import { afterEach, describe, expect, it, vi } from 'vitest';
import { readStaticBallHint, staticBallHintKey, writeStaticBallHint } from './staticBallSearchHint';

afterEach(() => vi.unstubAllGlobals());

describe('static ball search hints', () => {
  it('only reuses a hint in the same native identity and mode, regardless of key order', () => {
    const entries = new Map<string, string>();
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => entries.get(key),
      setItem: (key: string, value: string) => entries.set(key, value),
    });
    const good = staticBallHintKey('overhead', { width: 1920, height: 1080, pixel_format: 'NV12' });
    writeStaticBallHint(good, [1920, 1080], { center: [825, 525], radiusPx: 19 });
    expect(
      readStaticBallHint(
        staticBallHintKey('overhead', { pixel_format: 'NV12', height: 1080, width: 1920 }),
        [1920, 1080]
      )
    ).toEqual({ center: [825, 525], radiusPx: 19 });
    expect(
      readStaticBallHint(staticBallHintKey('elp', { width: 1920, height: 1080, pixel_format: 'NV12' }), [1920, 1080])
    ).toBeUndefined();
    expect(
      readStaticBallHint(
        staticBallHintKey('overhead', { width: 1920, height: 1080, pixel_format: 'MJPG' }),
        [1920, 1080]
      )
    ).toBeUndefined();
  });

  it('does not reuse missing or out-of-raster hints', () => {
    vi.stubGlobal('localStorage', {
      getItem: () => JSON.stringify({ center: [5, 400], radiusPx: 30 }),
    });
    expect(staticBallHintKey(undefined, { width: 640, height: 480 })).toBeUndefined();
    expect(readStaticBallHint('current-camera', [640, 480])).toBeUndefined();
  });
});
