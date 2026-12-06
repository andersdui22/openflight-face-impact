import type { OpticsCandidate } from '../components/RealShotCalibration';
import { savedContactOptics } from './savedContactOptics';

function finite(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

export function verifiedShape(value: unknown): value is OpticsCandidate {
  if (!value || typeof value !== 'object') return false;
  const row = value as OpticsCandidate & {
    schema?: unknown;
    optics: OpticsCandidate['optics'] & { camera_matrix?: unknown; distortion?: unknown };
    mode: { width?: unknown; height?: unknown };
  };
  if (
    row.schema !== 'openflight-real-shot-calibration-candidate-v1' ||
    !row.mode ||
    !finite(row.mode.width) ||
    !finite(row.mode.height) ||
    row.mode.width <= 0 ||
    row.mode.height <= 0 ||
    !row.optics ||
    !finite(row.optics.fit_rms_px) ||
    row.optics.fit_rms_px < 0 ||
    !Array.isArray(row.optics.held_out_rms_px) ||
    row.optics.held_out_rms_px.length < 3 ||
    row.optics.held_out_rms_px.length > 24 ||
    !row.optics.held_out_rms_px.every((score) => finite(score) && score >= 0 && score <= 1)
  )
    return false;
  const matrix = row.optics.camera_matrix;
  const distortion = row.optics.distortion;
  return (
    Array.isArray(matrix) &&
    matrix.length === 3 &&
    matrix.every((line) => Array.isArray(line) && line.length === 3 && line.every(finite)) &&
    matrix[0][0] > 0 &&
    matrix[1][1] > 0 &&
    matrix[0][1] === 0 &&
    matrix[1][0] === 0 &&
    matrix[2][0] === 0 &&
    matrix[2][1] === 0 &&
    matrix[2][2] === 1 &&
    Array.isArray(distortion) &&
    distortion.length === 5 &&
    distortion.every(finite)
  );
}

type SavedClub = { camera_identity: string; mode: Record<string, unknown>; calibration_json?: string };

export function savedOpticsCatalog(profiles: readonly SavedClub[]) {
  const unique = new Map<string, OpticsCandidate>();
  const contradictory = new Set<string>();
  for (const profile of profiles) {
    const source = savedContactOptics(profile.calibration_json, {
      id: '',
      identity: { opened: profile.camera_identity },
      mode: profile.mode,
    });
    if (!source) continue;
    const candidate: unknown = JSON.parse(source.raw);
    if (!verifiedShape(candidate)) continue;
    const known = unique.get(source.digest);
    if (known && JSON.stringify(known) !== JSON.stringify(candidate)) contradictory.add(source.digest);
    else unique.set(source.digest, candidate);
  }
  return [...unique.entries()].filter(([digest]) => !contradictory.has(digest)).map(([, candidate]) => candidate);
}

export function sameOpticsCamera(
  candidate: OpticsCandidate,
  identity: string | undefined,
  mode: Record<string, unknown> | undefined
) {
  return (
    !!mode &&
    !!identity &&
    candidate.camera_identity === identity &&
    Object.keys(mode).length === Object.keys(candidate.mode).length &&
    Object.entries(mode).every(([key, value]) => Object.hasOwn(candidate.mode, key) && candidate.mode[key] === value)
  );
}

export function chooseSavedOptics(
  candidates: readonly OpticsCandidate[],
  identity: string | undefined,
  mode: Record<string, unknown> | undefined,
  sourceRecordingId?: string
) {
  const matching = candidates.filter(
    (candidate) =>
      candidate.geometry === null &&
      candidate.recording_id !== sourceRecordingId &&
      sameOpticsCamera(candidate, identity, mode)
  );
  return matching.length === 1 ? matching[0] : null;
}
