import type { ClubCatalogDetails } from './clubCatalogDetails';
export type MetricPoint = [number, number];
type Impact = { x_mm: number; y_mm: number; radial_mm: number; x_bounds_mm: MetricPoint; y_bounds_mm: MetricPoint };
export type MetricProfile = {
  playerId: string;
  playerName: string;
  clubId: string;
  clubName: string;
  guest: boolean;
  catalogType?: ClubCatalogDetails['club_type'];
};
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
  session_id?: string;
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

export function comparableSessionSummaries(records: MetricShot[]) {
  const groups = new Map<string, MetricShot[]>();
  for (const shot of records) {
    if (!shot.session_id || !supportedEstimate(shot)) continue;
    const id = JSON.stringify([shot.session_id, metricGroupKey(shot)]);
    groups.set(id, [...(groups.get(id) ?? []), shot]);
  }
  return Array.from(groups, ([id, shots]) => ({ id, reference: shots[0], stats: metricSummary(shots)! }));
}

export function metricHeatCells(reference: MetricShot, records: MetricShot[]) {
  if (!supportedEstimate(reference)) return [];
  const { outline_xy_mm: outline } = reference;
  const x = outline.map(([a]) => a);
  const y = outline.map(([, b]) => b);
  const left = Math.min(...x),
    right = Math.max(...x),
    bottom = Math.min(...y),
    top = Math.max(...y);
  const dx = (right - left) / 8,
    dy = (top - bottom) / 6;
  if (!(dx > 0) || !(dy > 0)) return [];
  const bins = new Map<number, number>();
  for (const shot of records) {
    if (metricGroupKey(shot) !== metricGroupKey(reference) || !supportedEstimate(shot)) continue;
    const { x_mm: sx, y_mm: sy } = shot.impact;
    if (sx < left || sx > right || sy < bottom || sy > top) continue;
    const col = Math.min(7, Math.floor((sx - left) / dx));
    const row = Math.min(5, Math.floor((sy - bottom) / dy));
    const id = row * 8 + col;
    bins.set(id, (bins.get(id) ?? 0) + 1);
  }
  return Array.from(bins, ([id, count]) => ({
    x: left + (id % 8) * dx,
    y: bottom + Math.floor(id / 8) * dy,
    width: dx,
    height: dy,
    count,
  }));
}

export const impactDensityScale = [
  { upTo: 0.05, color: '#18864b', label: 'Green: up to 5%' },
  { upTo: 0.15, color: '#e0b522', label: 'Yellow: over 5% to 15%' },
  { upTo: 0.3, color: '#df772c', label: 'Orange: over 15% to 30%' },
  { upTo: 1, color: '#c83e49', label: 'Red: over 30%' },
] as const;

export function impactDensityBand(count: number, total: number) {
  if (!Number.isSafeInteger(count) || !Number.isSafeInteger(total) || count < 1 || count > total) return undefined;
  return impactDensityScale.find(({ upTo }) => count / total <= upTo);
}
