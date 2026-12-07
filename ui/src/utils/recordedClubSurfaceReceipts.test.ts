import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  savedRecordedSurfaceReview,
  saveRecordedSurfaceReview,
  type RecordedSurfaceEvidence,
} from './recordedClubSurfaceReceipts';
import { clubBagKey, readClubBag, writeClubBag, type NamedClub } from './realShotNamedClubStore';

const player = { id: 'named', name: 'Named test player' };
const profile: NamedClub = {
  id: 'driver',
  playerId: player.id,
  club: 'Driver',
  camera_identity: 'test camera',
  mode: { width: 640, height: 480, fps: 210, pixel_format: 'NV12' },
  reference_px: [
    [1, 1],
    [1, 7],
    [7, 7],
    [7, 1],
  ],
  calibration_json: 'exact optics',
  marker_geometry_review: {
    schema: 'openflight-club-marker-geometry-review-v1',
    player_id: player.id,
    club_id: 'driver',
    marker_count: 4,
    evidence_class: 'detached_candidate_review_only',
    tracking_geometry_ready: false,
    metric_impact_ready: false,
    physically_validated: false,
    markers_by_reference_index: [],
  },
};
const evidence: RecordedSurfaceEvidence = {
  recordingId: 'b'.repeat(32),
  surface: 'curved',
  handedness: 'right',
  fitIndexes: [0, 1, 2],
  checkIndexes: [3, 4],
  preview: {
    outline_xy: [
      [-25, -10],
      [25, -10],
      [25, 10],
      [-25, 10],
    ],
    fit_xy: Array.from({ length: 8 }, (_, i) => [i * 3, 0]),
    check_xy: Array.from({ length: 4 }, (_, i) => [i * 3, 3]),
  },
  independentSurfaceErrorMm: 0.3,
  independentScaleErrorMm: 0.1,
};

beforeEach(() => {
  const storage = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    setItem: (key: string, value: string) => storage.set(key, value),
    getItem: (key: string) => storage.get(key) ?? null,
  });
  vi.stubGlobal('window', new EventTarget());
  writeClubBag({ players: [player], profiles: [profile, { ...profile, id: 'other' }] });
});
afterEach(() => vi.unstubAllGlobals());

describe('saved recorded surface review', () => {
  it('keeps reference and live data, deduplicates unchanged reviews and retains revisions', async () => {
    await saveRecordedSurfaceReview(profile, evidence);
    await saveRecordedSurfaceReview(profile, evidence);
    const first = readClubBag().profiles[0];
    const { recorded_surface_reviews, ...untouched } = first;
    expect(untouched).toEqual(profile);
    expect(recorded_surface_reviews).toHaveLength(1);
    expect(recorded_surface_reviews?.[0]).toMatchObject({
      recordingId: evidence.recordingId,
      metricImpactReady: false,
      physicallyValidated: false,
    });
    expect(await savedRecordedSurfaceReview(first)).toMatchObject({
      hasPrior: true,
      review: recorded_surface_reviews?.[0],
    });
    expect(await savedRecordedSurfaceReview({ ...first, reference_px: [...profile.reference_px].reverse() })).toEqual({
      hasPrior: true,
      review: undefined,
    });
    await saveRecordedSurfaceReview(profile, { ...evidence, recordingId: 'c'.repeat(32) });
    expect(readClubBag().profiles[0].recorded_surface_reviews).toHaveLength(2);
    expect(readClubBag().profiles[1].recorded_surface_reviews).toBeUndefined();
  });

  it('preserves fresh measured XYZ and radii only for the exact saved marker binding', async () => {
    const markerGeometry = {
      markers: ['toe', 'top', 'heel', 'low'].map((markerId, i) => ({
        markerId,
        xyzMm: [i * 3, 10 - i, i * 0.7] as [number, number, number],
      })),
      bulgeRadiusMm: 250,
      rollRadiusMm: 280,
    };
    const exact: NamedClub = {
      ...profile,
      marker_geometry_review: {
        ...profile.marker_geometry_review!,
        markers_by_reference_index: markerGeometry.markers.map(({ markerId }) => ({
          marker_id: markerId,
          held_out_view_count: 2,
          held_out_max_error_px: 0.2,
        })),
      },
    };
    writeClubBag({ players: [player], profiles: [exact] });
    await saveRecordedSurfaceReview(exact, { ...evidence, markerGeometry });
    const updated = readClubBag().profiles[0];
    const review = (await savedRecordedSurfaceReview(updated)).review;
    expect(review?.markerGeometry).toEqual(markerGeometry);
    expect(updated.live_metric_setup).toBeUndefined();
    const before = localStorage.getItem(clubBagKey);
    await expect(
      saveRecordedSurfaceReview(exact, {
        ...evidence,
        markerGeometry: { ...markerGeometry, markers: [...markerGeometry.markers].reverse() },
      })
    ).rejects.toThrow('ordered marker');
    expect(localStorage.getItem(clubBagKey)).toBe(before);
  });

  it('refuses guest, changed optics and reused check frames without writing', async () => {
    const before = localStorage.getItem(clubBagKey);
    await expect(saveRecordedSurfaceReview({ ...profile, playerId: 'guest' }, evidence)).rejects.toThrow('named club');
    await expect(saveRecordedSurfaceReview({ ...profile, calibration_json: 'stale optics' }, evidence)).rejects.toThrow(
      'changed'
    );
    await expect(saveRecordedSurfaceReview(profile, { ...evidence, checkIndexes: [2, 4] })).rejects.toThrow(
      'independent views'
    );
    expect(localStorage.getItem(clubBagKey)).toBe(before);
  });
});
