import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  isStaticReviewOptics,
  readStaticReviewOptics,
  saveStaticReviewOptics,
  staticOpticsForRecording,
  exportStaticOpticsBackup,
  previewStaticOpticsRestore,
  restoreStaticOpticsBackup,
} from './staticReviewOptics';

const key = 'openflight.face-impact.static-review-optics.v1';
const fixture = (camera = 'primary', hash = 'a') => ({
  schema: 'openflight-real-shot-calibration-candidate-v1',
  recording_id: 'a'.repeat(32),
  camera_identity: camera,
  mode: { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1 },
  candidate_sha256: hash.repeat(64),
  geometry: null,
  optics: {
    camera_matrix: [
      [700, 0, 320],
      [0, 700, 240],
      [0, 0, 1],
    ],
    distortion: [0, 0, 0, 0, 0],
    fit_rms_px: 0.14,
    held_out_rms_px: [0.15, 0.18, 0.15],
  },
});

function store(saved: string | null = null) {
  const values = new Map<string, string>(saved === null ? [] : [[key, saved]]);
  vi.stubGlobal('window', {
    localStorage: {
      getItem: (id: string) => values.get(id) ?? null,
      setItem: (id: string, value: string) => values.set(id, value),
    },
  });
  return values;
}

afterEach(() => vi.unstubAllGlobals());

describe('standalone static review optics', () => {
  it('saves two exact camera revisions without a club profile or rewriting an identical revision', () => {
    const values = store();
    const a = fixture();
    const b = fixture('overhead', 'b');
    expect(saveStaticReviewOptics(a)).toEqual([a]);
    expect(saveStaticReviewOptics(b)).toEqual([a, b]);
    const old = values.get(key);
    expect(saveStaticReviewOptics(a)).toEqual([a, b]);
    expect(values.get(key)).toBe(old);
    expect(readStaticReviewOptics()).toEqual([a, b]);
  });
  it('never overwrites same-label optics with changed mode or values', () => {
    const values = store();
    const original = fixture();
    saveStaticReviewOptics(original);
    const old = values.get(key);
    const changed = { ...original, mode: { ...original.mode, numerator: 60 } };
    expect(() => saveStaticReviewOptics(changed)).toThrow('different saved contents');
    expect(values.get(key)).toBe(old);
  });
  it('does not silently replace an unreadable prior inventory', () => {
    const invalid = '{invalid';
    const values = store(invalid);
    expect(readStaticReviewOptics()).toEqual([]);
    expect(() => saveStaticReviewOptics(fixture())).toThrow();
    expect(values.get(key)).toBe(invalid);
  });
  it('refuses to evict a saved candidate when full', () => {
    const full = JSON.stringify({ version: 1, optics: [...'0123456789abcdef'].map((h) => fixture('camera', h)) });
    const values = store(full);
    expect(readStaticReviewOptics()).toHaveLength(16);
    const extra = { ...fixture(), candidate_sha256: '01'.repeat(32) };
    expect(() => saveStaticReviewOptics(extra)).toThrow('inventory is full');
    expect(values.get(key)).toBe(full);
  });
  it('excludes club geometry and invalid optics shapes', () => {
    expect(isStaticReviewOptics({ ...fixture(), geometry: {} })).toBe(false);
    expect(isStaticReviewOptics({ ...fixture(), recording_id: 'arbitrary' })).toBe(false);
    expect(isStaticReviewOptics({ ...fixture(), optics: { ...fixture().optics, held_out_rms_px: [0.8] } })).toBe(false);
    expect(isStaticReviewOptics({ ...fixture(), optics: { ...fixture().optics, camera_matrix: [] } })).toBe(false);
  });
});

describe('static optics backup', () => {
  const makeBackup = (...optics: ReturnType<typeof fixture>[]) =>
    JSON.stringify({ schema: 'openflight-static-review-optics-backup-v1', optics });

  it('previews separately and adds only values not already saved', () => {
    const values = store();
    const earlier = fixture();
    const incoming = fixture('overhead', 'b');
    saveStaticReviewOptics(earlier);
    expect(exportStaticOpticsBackup()).toBe(makeBackup(earlier));
    const before = values.get(key);
    const plan = previewStaticOpticsRestore(makeBackup(earlier, incoming));
    expect(plan.additions).toEqual([incoming]);
    expect(plan.identicalCount).toBe(1);
    expect(values.get(key)).toBe(before);
    expect(restoreStaticOpticsBackup(plan)).toEqual([earlier, incoming]);
    expect(exportStaticOpticsBackup()).toBe(makeBackup(earlier, incoming));
  });

  it('rejects a conflicting batch without adding otherwise valid proposals', () => {
    const values = store();
    const original = fixture();
    saveStaticReviewOptics(original);
    const before = values.get(key);
    expect(() => previewStaticOpticsRestore(makeBackup(fixture('new', 'b'), fixture('other')))).toThrow('conflicts');
    expect(values.get(key)).toBe(before);
  });

  it('detects an intervening save before applying a reviewed batch', () => {
    const values = store();
    const review = previewStaticOpticsRestore(makeBackup(fixture()));
    saveStaticReviewOptics(fixture('overhead', 'b'));
    const before = values.get(key);
    expect(() => restoreStaticOpticsBackup(review)).toThrow('changed after preview');
    expect(values.get(key)).toBe(before);
  });

  it('rejects unrelated or duplicate archives', () => {
    const values = store();
    expect(() => previewStaticOpticsRestore(JSON.stringify({ version: 1, optics: [fixture()] }))).toThrow(
      'Choose an OpenFlight'
    );
    expect(() => previewStaticOpticsRestore(makeBackup(fixture(), fixture()))).toThrow('unreadable');
    expect(values.get(key)).toBeUndefined();
  });
});

it('offers only a separate same-camera, exact native-mode fit for the current guide', () => {
  const match = fixture();
  const candidates = [
    match,
    fixture('different camera', 'b'),
    { ...fixture('primary', 'c'), mode: { ...match.mode, numerator: 60 } },
    { ...fixture('primary', 'd'), recording_id: 'b'.repeat(32) },
  ];
  expect(
    staticOpticsForRecording(candidates, { id: 'b'.repeat(32), mode: match.mode, identity: { opened: 'primary' } })
  ).toEqual([match]);
  expect(staticOpticsForRecording(candidates, { id: 'b'.repeat(32), mode: match.mode })).toEqual([]);
});
