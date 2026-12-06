import { describe, expect, it } from 'vitest';
import { clubCalibrationProgress } from './clubCalibrationProgress';
import type { NamedClub } from './realShotNamedClubStore';

const mode = { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1, format: 2 };
const optics = JSON.stringify({
  schema: 'openflight-real-shot-calibration-candidate-v1',
  camera_identity: 'camera',
  candidate_sha256: 'a'.repeat(64),
  recording_id: 'optics-test',
  mode,
  geometry: null,
  optics: {
    camera_matrix: [
      [700, 0, 320],
      [0, 701, 240],
      [0, 0, 1],
    ],
    distortion: [0, 0, 0, 0, 0],
    fit_rms_px: 0.1,
    held_out_rms_px: [0.2, 0.3, 0.4],
  },
});
const club: NamedClub = {
  id: 'my-club',
  playerId: 'player',
  club: 'Synthetic driver',
  camera_identity: 'camera',
  mode,
  reference_px: [
    [1, 1],
    [1, 6],
    [8, 6],
    [8, 1],
  ],
  calibration_json: optics,
};
const input = {
  club,
  activeIdentity: 'camera',
  activeMode: mode,
  allClubs: [club],
  marker: 'matches' as const,
  surface: 'saved' as const,
  unsaved: false,
};

describe('calibration progress', () => {
  it('distinguishes matching optics, review candidates and physical accuracy', () => {
    const value = clubCalibrationProgress(input);
    expect(value.optics).toEqual({ label: 'Saved optics match this camera and mode', tone: 'ready' });
    expect(value.marker.tone).toBe('review');
    expect(value.surface.label).toContain('not used for live measurements');
    expect(value.next).toContain('independent strike reference');
  });

  it('keeps saved data separate when the device, mode or marker reference changes', () => {
    for (const changed of [{ activeIdentity: 'other' }, { activeMode: { ...mode, numerator: 120 } }]) {
      const wrongCamera = clubCalibrationProgress({ ...input, ...changed });
      expect(wrongCamera.optics.label).toContain('another camera or mode');
      expect(wrongCamera.surface).toEqual(clubCalibrationProgress(input).surface);
      expect(wrongCamera.next).toContain('Switch back');
    }
    const stale = clubCalibrationProgress({ ...input, marker: 'stale', surface: 'stale' });
    expect(stale.next).toContain('Keep the matching camera optics');
    expect(stale.surface.label).toContain('retained');
    expect(clubCalibrationProgress({ ...input, unsaved: true }).next).toContain('have not changed');
  });

  it('recommends reusing saved matching optics instead of repeating their fit', () => {
    const unlinked = { ...club, calibration_json: undefined };
    const value = clubCalibrationProgress({ ...input, club: unlinked, marker: 'missing', surface: 'missing' });
    expect(value.optics.label).toBe('Compatible saved optics available');
    expect(value.next).toContain('reuse compatible saved optics');
    expect(value.next).toContain('Fit new optics only if needed');
    expect(clubCalibrationProgress({ ...input, activeIdentity: undefined }).next).toContain('Keep the saved optics');
  });
});
