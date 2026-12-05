import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { encodeNamedProfileBackup } from './realShotProfileBackup';
import {
  clubBagKey,
  currentScanCandidate,
  observeClubBag,
  readClubBag,
  saveRegistrationCandidate,
  writeClubBag,
  type NamedClub,
} from './realShotNamedClubStore';

const mesh = 'a'.repeat(64);
const input = JSON.stringify({ mesh_sha256: mesh, confirmed_pairs: true });
const review = {
  mesh_sha256: mesh,
  fit_rms_mm: 0.1,
  fit_max_error_mm: 0.15,
  held_out_rms_mm: 0.25,
  held_out_max_error_mm: 0.3,
  physically_validated: false as const,
  metric_impact_ready: false as const,
};
const club: NamedClub = {
  id: 'five',
  playerId: 'player',
  club: 'Driver',
  mode: { width: 640, height: 480, fps: 210, pixel_format: 'NV12' },
  camera_identity: 'test camera',
  reference_px: [
    [10, 10],
    [30, 10],
    [11, 40],
    [31, 39],
  ],
  calibration_json: 'optics revision one',
};
const player = { id: 'player', name: 'Named player' };
const other = { ...club, id: 'other', club: 'Iron' };

beforeEach(() => {
  const storage = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    setItem: (key: string, value: string) => storage.set(key, value),
    getItem: (key: string) => storage.get(key) ?? null,
  });
  vi.stubGlobal('window', new EventTarget());
  writeClubBag({ players: [player], profiles: [club, other] });
});

afterEach(() => vi.unstubAllGlobals());

describe('saved scan candidate', () => {
  it('updates only the selected club durably and never exports a measure or evidence', () => {
    const changed = vi.fn();
    const stop = observeClubBag(changed);
    saveRegistrationCandidate(club, input, review);
    expect(changed).toHaveBeenCalledOnce();
    stop();
    const saved = readClubBag();
    expect(saved.profiles[1]).toEqual(other);
    expect(currentScanCandidate(saved.profiles[0], mesh)).toMatchObject({ reviewedInput: input, review });
    expect(saved.profiles[0].calibration_json).toBe(club.calibration_json);
    expect(saved.profiles[0].live_metric_setup).toBeUndefined();
    expect(encodeNamedProfileBackup(saved)).not.toContain(mesh);
  });

  it('withholds attachment for different bytes, marker order, optics, identity and native mode', () => {
    saveRegistrationCandidate(club, input, review);
    const saved = readClubBag().profiles[0];
    expect(currentScanCandidate(saved, 'b'.repeat(64))).toBeUndefined();
    expect(currentScanCandidate({ ...saved, reference_px: [...saved.reference_px].reverse() })).toBeUndefined();
    expect(currentScanCandidate({ ...saved, calibration_json: 'different revision' })).toBeUndefined();
    expect(currentScanCandidate({ ...saved, camera_identity: 'other camera' })).toBeUndefined();
    expect(currentScanCandidate({ ...saved, mode: { ...saved.mode, fps: 120 } })).toBeUndefined();
    expect(currentScanCandidate({ ...saved, playerId: 'other' })).toBeUndefined();
    expect(currentScanCandidate({ ...saved, id: 'other-club' })).toBeUndefined();
  });

  it('rejects stale targets, the guest bag, missing confirmation and different source digest without writing', () => {
    const before = localStorage.getItem(clubBagKey);
    expect(() => saveRegistrationCandidate({ ...club, club: 'Stale' }, input, review)).toThrow('changed');
    expect(() => saveRegistrationCandidate({ ...club, playerId: 'guest' }, input, review)).toThrow('named player');
    expect(() => saveRegistrationCandidate(club, '{}', review)).toThrow('current mesh');
    expect(() => saveRegistrationCandidate(club, input, { ...review, mesh_sha256: 'b'.repeat(64) })).toThrow(
      'current mesh'
    );
    expect(localStorage.getItem(clubBagKey)).toBe(before);
  });
});
