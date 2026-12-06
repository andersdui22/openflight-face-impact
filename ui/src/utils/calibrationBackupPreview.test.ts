import { describe, expect, it } from 'vitest';
import { readCalibrationBackupPreview } from './calibrationBackupPreview';

const live = { identity: 'native-elp', mode: { width: 640, height: 480, format: 2 } };
const candidate = {
  schema: 'openflight-real-shot-calibration-candidate-v1',
  recording_id: 'backed-up-optics',
  camera_identity: live.identity,
  mode: live.mode,
  candidate_sha256: 'a'.repeat(64),
  optics: {
    camera_matrix: [
      [500, 0, 320],
      [0, 510, 240],
      [0, 0, 1],
    ],
    distortion: [0, 0, 0, 0, 0],
    fit_rms_px: 0.1,
    held_out_rms_px: [0.1, 0.2, 0.3],
  },
  geometry: null,
  physically_validated: false,
  metric_impact_ready: false,
};
function reviewed(value: unknown = candidate) {
  return {
    optics_status: 'original_fit_reproduced',
    archived: false,
    physically_validated: false,
    metric_impact_ready: false,
    optics_candidate_json: JSON.stringify(value),
    saved_optics_sha256: 'b'.repeat(64),
    fit_images: 10,
    validation_images: 3,
  };
}

describe('portable calibration backup preview', () => {
  it('accepts verified optical data for this exact camera only', () => {
    expect(readCalibrationBackupPreview(reviewed(), live)).toMatchObject({
      kind: 'verified',
      candidate,
      fitImages: 10,
      validationImages: 3,
    });
    for (const altered of [
      { ...candidate, geometry: {} },
      { ...candidate, physically_validated: true },
      { ...candidate, camera_identity: 'another' },
      { ...candidate, mode: { ...live.mode, format: 3 } },
      { ...candidate, optics: { ...candidate.optics, distortion: [] } },
    ]) {
      expect(() => readCalibrationBackupPreview(reviewed(altered), live)).toThrow();
    }
  });

  it('treats multiple profiles as choices and rejects duplicate or malformed entries', () => {
    const response = {
      optics_status: 'choose_matching_profile',
      archived: false,
      physically_validated: false,
      metric_impact_ready: false,
      choices: [
        { profile: 1, club_id: 'driver', club: 'Driver' },
        { profile: 1, club_id: 'iron', club: 'Iron' },
      ],
    };
    expect(readCalibrationBackupPreview(response, live)).toEqual({ kind: 'choose', choices: response.choices });
    expect(() =>
      readCalibrationBackupPreview({ ...response, choices: [response.choices[0], response.choices[0]] }, live)
    ).toThrow();
    expect(() => readCalibrationBackupPreview({ ...response, archived: true }, live)).toThrow();
  });
});
