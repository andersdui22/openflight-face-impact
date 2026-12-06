import { guestId, readClubBag, writeClubBag, type NamedClub } from './realShotNamedClubStore';
import { isSurfacePreview, type SurfacePreview } from './recordedSurfacePreview';

export type RecordedSurfaceEvidence = {
  recordingId: string;
  fitIndexes: number[];
  checkIndexes: number[];
  surface: 'planar' | 'curved';
  handedness: 'left' | 'right';
  preview: SurfacePreview;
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

function binding(profile: NamedClub) {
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
  const sha = await digest(binding(profile));
  // Older reviews are retained, but do not become current under changed optics
  // or a different ordered marker reference.
  return {
    review: records
      .slice()
      .reverse()
      .find((item) => item.profileBindingSha256 === sha),
    hasPrior: true,
  };
}

export async function saveRecordedSurfaceReview(snapshot: NamedClub, evidence: RecordedSurfaceEvidence) {
  if (!isEvidence(evidence)) throw new Error('Review the exact original fitting and independent views again.');
  if (snapshot.playerId === guestId || !snapshot.calibration_json || !snapshot.marker_geometry_review)
    throw new Error('Choose a saved named club with matching optics and markers.');
  const profileBindingSha256 = await digest(binding(snapshot));
  const latest = readClubBag();
  const current = latest.profiles.find((item) => item.id === snapshot.id && item.playerId === snapshot.playerId);
  if (
    !current ||
    !latest.players.some((player) => player.id === snapshot.playerId) ||
    binding(current) !== binding(snapshot)
  )
    throw new Error('The saved club changed. Select it again and repeat the review.');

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
