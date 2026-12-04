export type MetricPoint = [number, number];
type Impact = { x_mm: number; y_mm: number; radial_mm: number; x_bounds_mm: MetricPoint; y_bounds_mm: MetricPoint };
export type MetricProfile = { playerId: string; playerName: string; clubId: string; clubName: string; guest: boolean };
export type MetricReview = {
  status: string;
  recording_id: string;
  physically_validated: boolean;
  calibration_id: string;
  club_model_id: string;
  departure_bracket_indexes: MetricPoint;
  outline_xy_mm: MetricPoint[] | null;
  impact: Impact | null;
  archived?: boolean;
  history_error?: string;
};

export type MetricShot = MetricReview & {
  impact: Impact;
  outline_xy_mm: MetricPoint[];
  profile: MetricProfile | null;
  geometryRevision: string;
  savedAt: string;
};

const finite = (n: unknown) => typeof n === 'number' && Number.isFinite(n);

function point(value: unknown): value is MetricPoint {
  return Array.isArray(value) && value.length === 2 && value.every(finite);
}

function supportedEstimate(value: MetricReview | null): value is MetricReview & {
  impact: Impact;
  outline_xy_mm: MetricPoint[];
} {
  const impact = value?.impact;
  const bracket = value?.departure_bracket_indexes;
  return !!(
    value &&
    value.status === 'calibrated_input_estimate' &&
    value.physically_validated === false &&
    typeof value.recording_id === 'string' &&
    value.recording_id &&
    typeof value.calibration_id === 'string' &&
    value.calibration_id &&
    typeof value.club_model_id === 'string' &&
    value.club_model_id &&
    point(bracket) &&
    bracket[0] >= 0 &&
    Number.isSafeInteger(bracket[0]) &&
    Number.isSafeInteger(bracket[1]) &&
    bracket[1] === bracket[0] + 1 &&
    Array.isArray(value.outline_xy_mm) &&
    value.outline_xy_mm.length >= 3 &&
    value.outline_xy_mm.every(point) &&
    impact &&
    finite(impact.x_mm) &&
    finite(impact.y_mm) &&
    finite(impact.radial_mm) &&
    impact.radial_mm >= 0 &&
    point(impact.x_bounds_mm) &&
    point(impact.y_bounds_mm) &&
    impact.x_bounds_mm[0] <= impact.x_mm &&
    impact.x_mm <= impact.x_bounds_mm[1] &&
    impact.y_bounds_mm[0] <= impact.y_mm &&
    impact.y_mm <= impact.y_bounds_mm[1]
  );
}

export function archivedMetricEstimates(rows: (MetricShot | null)[]): MetricShot[] {
  return rows.filter((entry): entry is MetricShot => entry !== null && supportedEstimate(entry));
}

export function makeMetricShot(review: MetricReview, recordingId: string, profile: MetricProfile | null): MetricShot {
  if (!supportedEstimate(review) || review.recording_id !== recordingId) {
    throw new Error('The review did not return a supported estimate for this recording.');
  }
  return { ...review, profile, geometryRevision: 'unsaved', savedAt: new Date().toISOString() };
}

export function metricGroupKey(shot: MetricShot) {
  return JSON.stringify([
    shot.profile?.playerId,
    shot.profile?.clubId,
    shot.profile ? null : shot.recording_id,
    shot.calibration_id,
    shot.club_model_id,
    shot.geometryRevision,
  ]);
}

export function metricShotKey(shot: MetricShot) {
  return JSON.stringify([metricGroupKey(shot), shot.recording_id, shot.departure_bracket_indexes]);
}

export function metricSummary(records: MetricShot[]) {
  const latest = records.at(-1);
  if (!latest) return null;
  const same = records.filter((entry) => metricGroupKey(entry) === metricGroupKey(latest));
  const count = same.length;
  const x = same.reduce((total, entry) => total + entry.impact.x_mm / count, 0);
  const y = same.reduce((total, entry) => total + entry.impact.y_mm / count, 0);
  const rms =
    count > 1
      ? Math.sqrt(
          same.reduce((total, entry) => total + (entry.impact.x_mm - x) ** 2 + (entry.impact.y_mm - y) ** 2, 0) / count
        )
      : null;
  return { count, x, y, rms };
}
