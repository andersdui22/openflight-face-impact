import { guestId, readClubBag, writeClubBag, type NamedClub } from './realShotNamedClubStore';
import { isSurfacePreview, type SurfacePreview } from './recordedSurfacePreview';

export type RecordedMarkerGeometry = {
  markers: { markerId: string; xyzMm: number[] }[];
  bulgeRadiusMm?: number;
  rollRadiusMm?: number;
};

export type RecordedSurfaceEvidence = {
  recordingId: string;
  fitIndexes: number[];
  checkIndexes: number[];
  surface: 'planar' | 'curved';
  handedness: 'left' | 'right';
  preview: SurfacePreview;
  markerGeometry?: RecordedMarkerGeometry;
  independentSurfaceErrorMm: number;
  independentScaleErrorMm: number;
};
export type RecordedSurfaceReceipt = RecordedSurfaceEvidence & {
  schema: 'openflight-saved-recorded-surface-review-v1';
  profileBindingSha256: string;
  physicallyValidated: false;
  metricImpactReady: false;
};
const hashHex = /^[a-f0-9]{64}$/;
const maxReviews = 20;

export function recordedSurfaceProfileBinding(profile: NamedClub) {
  return JSON.stringify([
    profile.playerId,
    profile.id,
    profile.camera_identity,
    Object.entries(profile.mode).sort(([a], [b]) => a.localeCompare(b)),
    profile.reference_px,
    profile.calibration_json,
    profile.marker_geometry_review,
  ]);
}

async function digest(input: string) {
  const sha = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(input));
  return [...new Uint8Array(sha)].map((value) => value.toString(16).padStart(2, '0')).join('');
}

function validMarkerGeometry(row: RecordedSurfaceEvidence) {
  const geometry = row.markerGeometry;
  if (geometry === undefined) return true; // Older receipts remain review-only.
  if (!geometry || !Array.isArray(geometry.markers) || ![4, 5].includes(geometry.markers.length)) return false;
  const labels = new Set<string>();
  for (const point of geometry.markers) {
    if (
      !point ||
      typeof point.markerId !== 'string' ||
      point.markerId !== point.markerId.trim() ||
      !point.markerId.length ||
      point.markerId.length > 128 ||
      labels.has(point.markerId) ||
      !Array.isArray(point.xyzMm) ||
      point.xyzMm.length !== 3 ||
      !point.xyzMm.every((value) => Number.isFinite(value) && Math.abs(value) <= 500)
    )
      return false;
    labels.add(point.markerId);
  }
  if (row.surface === 'planar') return geometry.bulgeRadiusMm === undefined && geometry.rollRadiusMm === undefined;
  const support = row.preview.outline_xy;
  const { bulgeRadiusMm, rollRadiusMm } = geometry;
  return (
    typeof bulgeRadiusMm === 'number' &&
    Number.isFinite(bulgeRadiusMm) &&
    bulgeRadiusMm > Math.max(...support.map(([x]) => Math.abs(x))) &&
    typeof rollRadiusMm === 'number' &&
    Number.isFinite(rollRadiusMm) &&
    rollRadiusMm > Math.max(...support.map(([, y]) => Math.abs(y)))
  );
}

function matchesMarkerOrder(profile: NamedClub, geometry?: RecordedMarkerGeometry) {
  if (!geometry) return true;
  const saved = profile.marker_geometry_review?.markers_by_reference_index;
  return (
    Array.isArray(saved) &&
    geometry.markers.length === profile.reference_px.length &&
    geometry.markers.length === saved.length &&
    geometry.markers.every((marker, index) => marker.markerId === saved[index]?.marker_id)
  );
}

function isEvidence(value: unknown): value is RecordedSurfaceEvidence {
  if (!value || typeof value !== 'object') return false;
  const row = value as RecordedSurfaceEvidence;
  const indexes = (list: unknown, min: number): list is number[] =>
    Array.isArray(list) &&
    list.length >= min &&
    list.length <= 24 &&
    list.every((index) => Number.isSafeInteger(index) && index >= 0);
  return (
    typeof row.recordingId === 'string' &&
    /^[a-f0-9]{32}$/.test(row.recordingId) &&
    indexes(row.fitIndexes, 3) &&
    indexes(row.checkIndexes, 2) &&
    new Set([...row.fitIndexes, ...row.checkIndexes]).size === row.fitIndexes.length + row.checkIndexes.length &&
    ['planar', 'curved'].includes(row.surface) &&
    ['left', 'right'].includes(row.handedness) &&
    isSurfacePreview(row.preview) &&
    validMarkerGeometry(row) &&
    [row.independentSurfaceErrorMm, row.independentScaleErrorMm].every(
      (number) => typeof number === 'number' && Number.isFinite(number) && number >= 0 && number <= 0.75
    )
  );
}

function isReceipt(value: unknown): value is RecordedSurfaceReceipt {
  if (!isEvidence(value)) return false;
  const receipt = value as RecordedSurfaceReceipt;
  return (
    receipt.schema === 'openflight-saved-recorded-surface-review-v1' &&
    hashHex.test(receipt.profileBindingSha256) &&
    receipt.physicallyValidated === false &&
    receipt.metricImpactReady === false
  );
}

export async function savedRecordedSurfaceReview(profile: NamedClub) {
  const records = (Array.isArray(profile.recorded_surface_reviews) ? profile.recorded_surface_reviews : []).filter(
    isReceipt
  );
  if (!records.length) return { review: undefined, hasPrior: false };
  const sha = await digest(recordedSurfaceProfileBinding(profile));
  // Older reviews are retained, but do not become current under changed optics
  // or a different ordered marker reference.
  return {
    review: records
      .slice()
      .reverse()
      .find((item) => item.profileBindingSha256 === sha && matchesMarkerOrder(profile, item.markerGeometry)),
    hasPrior: true,
  };
}

export async function saveRecordedSurfaceReview(snapshot: NamedClub, evidence: RecordedSurfaceEvidence) {
  if (!isEvidence(evidence)) throw new Error('Review the exact original fitting and independent views again.');
  if (snapshot.playerId === guestId || !snapshot.calibration_json || !snapshot.marker_geometry_review)
    throw new Error('Choose a saved named club with matching optics and markers.');
  const profileBindingSha256 = await digest(recordedSurfaceProfileBinding(snapshot));
  const latest = readClubBag();
  const current = latest.profiles.find((item) => item.id === snapshot.id && item.playerId === snapshot.playerId);
  if (
    !current ||
    !latest.players.some((player) => player.id === snapshot.playerId) ||
    recordedSurfaceProfileBinding(current) !== recordedSurfaceProfileBinding(snapshot)
  )
    throw new Error('The saved club changed. Select it again and repeat the review.');

  if (!matchesMarkerOrder(current, evidence.markerGeometry))
    throw new Error('Review the exact ordered marker binding for this club again.');

  const geometry = evidence.markerGeometry;
  const receipt: RecordedSurfaceReceipt = {
    schema: 'openflight-saved-recorded-surface-review-v1',
    profileBindingSha256,
    physicallyValidated: false,
    metricImpactReady: false,
    recordingId: evidence.recordingId,
    fitIndexes: [...evidence.fitIndexes],
    checkIndexes: [...evidence.checkIndexes],
    surface: evidence.surface,
    handedness: evidence.handedness,
    preview: {
      outline_xy: evidence.preview.outline_xy.map(([x, y]) => [x, y]),
      fit_xy: evidence.preview.fit_xy.map(([x, y]) => [x, y]),
      check_xy: evidence.preview.check_xy.map(([x, y]) => [x, y]),
    },
    ...(geometry && {
      markerGeometry: {
        ...(evidence.surface === 'curved' && {
          bulgeRadiusMm: geometry.bulgeRadiusMm,
          rollRadiusMm: geometry.rollRadiusMm,
        }),
        markers: geometry.markers.map(({ markerId, xyzMm }) => ({ markerId, xyzMm: [...xyzMm] })),
      },
    }),
    independentSurfaceErrorMm: evidence.independentSurfaceErrorMm,
    independentScaleErrorMm: evidence.independentScaleErrorMm,
  };
  const existing = Array.isArray(current.recorded_surface_reviews) ? current.recorded_surface_reviews : [];
  if (existing.some((item) => JSON.stringify(item) === JSON.stringify(receipt))) return;
  if (existing.length >= maxReviews) throw new Error('This club already has 20 saved reviews; no data was replaced.');
  writeClubBag({
    ...latest,
    profiles: latest.profiles.map((item) =>
      item === current ? { ...item, recorded_surface_reviews: [...existing, receipt] } : item
    ),
  });
}
