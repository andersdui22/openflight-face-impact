import { describe, expect, it } from 'vitest';
import { chooseSavedOptics, savedOpticsCatalog } from './savedOpticsCatalog';

const mode = { width: 640, height: 480, pixel_format: 'NV12', numerator: 210, denominator: 1 };
const saved = {
  schema: 'openflight-real-shot-calibration-candidate-v1',
  camera_identity: 'elp',
  mode,
  recording_id: 'checkerboard',
  candidate_sha256: 'a'.repeat(64),
  optics: {
    camera_matrix: [
      [710, 0, 318],
      [0, 712, 236],
      [0, 0, 1],
    ],
    distortion: [0.1, -0.02, 0.001, -0.001, 0],
    fit_rms_px: 0.13,
    held_out_rms_px: [0.12, 0.13, 0.14],
  },
  geometry: null,
};
const profile = (value: unknown) => ({ camera_identity: 'elp', mode, calibration_json: JSON.stringify(value) });

describe('saved named calibration optics', () => {
  it('recovers the original fitted camera optics without using other modes or the fitting clip', () => {
    const catalog = savedOpticsCatalog([profile(saved), profile(saved)]);
    expect(catalog).toEqual([saved]);
    expect(chooseSavedOptics(catalog, 'elp', mode)).toEqual(saved);
    expect(chooseSavedOptics(catalog, 'overhead', mode)).toBeNull();
    expect(chooseSavedOptics(catalog, 'elp', { ...mode, numerator: 60 })).toBeNull();
    expect(chooseSavedOptics(catalog, 'elp', mode, 'checkerboard')).toBeNull();
  });

  it('requires numerical optics, rejects conflicting provenance, and never copies club measurements', () => {
    const onlyError = { ...saved, optics: { fit_rms_px: 0.13, held_out_rms_px: [0.12, 0.13, 0.14] } };
    expect(savedOpticsCatalog([profile(onlyError)])).toEqual([]);
    expect(savedOpticsCatalog([profile(saved), profile({ ...saved, recording_id: 'conflict' })])).toEqual([]);
    expect(
      chooseSavedOptics(
        savedOpticsCatalog([
          profile(saved),
          profile({
            ...saved,
            candidate_sha256: 'b'.repeat(64),
            recording_id: 'other-checkerboard',
          }),
        ]),
        'elp',
        mode
      )
    ).toBeNull();
    const withGeometry = savedOpticsCatalog([profile({ ...saved, geometry: { surface: 'planar' } })]);
    expect(withGeometry).toHaveLength(1);
    expect(chooseSavedOptics(withGeometry, 'elp', mode)).toBeNull();
  });
});
