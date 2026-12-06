import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { encodeNamedProfileBackup } from './realShotProfileBackup';
import {
  clubBagKey,
  currentScanCandidate,
  liveSetupAfterProfileEdit,
  observeClubBag,
  readClubBag,
  sameOrderedMarkerReference,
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

describe('editing a calibrated club reference', () => {
  const prior: NonNullable<NamedClub['live_metric_setup']> = {
    schema: 'openflight-live-metric-setup-v1',
    face_handedness: 'right',
    face_reference: {
      family: 'iron',
      surface: 'planar',
      model_id: 'measured face',
      evidence_source: 'physical measurements',
      marker_xy_mm: [
        [-20, -8],
        [-15, 8],
        [19, 9],
        [25, -5],
      ],
      face_outline_xy_mm: [
        [-30, -15],
        [-30, 15],
        [30, 15],
        [30, -15],
      ],
    },
    marker_ids_in_face_order: ['A', 'B', 'C', 'D'],
    reference_marker_ids: ['B', 'D', 'A', 'C'],
    marker_binding_source: 'reviewed on the old picture',
    reference_confirmed: true,
    ball_radius_mm: 21.3,
    ball_radius_source: 'measured ball',
  };

  it('retains the active assignment only on an unchanged, ordered pixel reference', () => {
    const current = { ...club, live_metric_setup: prior };
    const exactCopy = JSON.parse(JSON.stringify(club.reference_px));
    expect(sameOrderedMarkerReference(club.reference_px, exactCopy)).toBe(true);
    expect(liveSetupAfterProfileEdit(current, false).live_metric_setup).toBe(prior);
    expect(sameOrderedMarkerReference(club.reference_px, [...club.reference_px].reverse())).toBe(false);
    exactCopy[0][0] += 0.0001;
    expect(sameOrderedMarkerReference(club.reference_px, exactCopy)).toBe(false);
  });

  it('retains measurements durably, but drops the old image binding and approval', () => {
    const current = { ...club, live_metric_setup: prior };
    const next = {
      ...current,
      reference_px: [...club.reference_px].reverse(),
      ...liveSetupAfterProfileEdit(current, true),
    };
    writeClubBag({ players: [player], profiles: [next, other] });
    const saved = readClubBag().profiles[0];
    const expected = {
      face_handedness: 'right',
      face_reference: prior.face_reference,
      ball_radius_mm: 21.3,
      ball_radius_source: 'measured ball',
    };
    expect(saved.calibration_json).toBe(club.calibration_json);
    expect(saved.live_metric_setup).toBeUndefined();
    expect(saved.retained_live_measurements).toEqual(expected);
    expect(liveSetupAfterProfileEdit(saved, true).retained_live_measurements).toEqual(expected);
    expect(encodeNamedProfileBackup(readClubBag())).not.toContain('physical measurements');
  });

  it('does not assign a physical handedness to a legacy setup', () => {
    const legacy = { ...prior, face_handedness: undefined };
    const retained = liveSetupAfterProfileEdit({ ...club, live_metric_setup: legacy }, true);
    expect(retained.retained_live_measurements).not.toHaveProperty('face_handedness');
  });
});
