import type { OpticsCandidate } from '../components/RealShotCalibration';
import { sameOpticsCamera, verifiedShape } from './savedOpticsCatalog';

export type BackupCamera = { identity: string; mode: Record<string, unknown> };
export type BackupChoice = { profile: number; club_id: string; club: string | null };
export type BackupPreview =
  | { kind: 'choose'; choices: BackupChoice[] }
  | { kind: 'verified'; candidate: OpticsCandidate; fitImages: number; validationImages: number };

const verifiedCount = (value: unknown, minimum: number): value is number =>
  typeof value === 'number' && Number.isSafeInteger(value) && value >= minimum && value <= 24;

export function backupCameraKey(camera?: BackupCamera) {
  return camera
    ? JSON.stringify([camera.identity, Object.entries(camera.mode).sort(([a], [b]) => a.localeCompare(b))])
    : '';
}

function isChoice(value: unknown): value is BackupChoice {
  if (!value || typeof value !== 'object') return false;
  const row = value as BackupChoice;
  return (
    Number.isSafeInteger(row.profile) &&
    row.profile >= 1 &&
    row.profile <= 1024 &&
    typeof row.club_id === 'string' &&
    row.club_id.length > 0 &&
    row.club_id.length <= 128 &&
    (row.club === null || (typeof row.club === 'string' && row.club.length <= 80))
  );
}

export function readCalibrationBackupPreview(value: unknown, camera: BackupCamera): BackupPreview {
  if (!value || typeof value !== 'object') throw new Error('The local backup review did not return valid evidence.');
  const row = value as Record<string, unknown>;
  if (row.archived !== false || row.physically_validated !== false || row.metric_impact_ready !== false) {
    throw new Error('The backup result is not a read-only optics candidate.');
  }
  if (
    row.optics_status === 'choose_matching_profile' &&
    Array.isArray(row.choices) &&
    row.choices.length >= 2 &&
    row.choices.length <= 40 &&
    row.choices.every(isChoice)
  ) {
    const choices: BackupChoice[] = row.choices;
    if (new Set(choices.map(({ profile, club_id }) => JSON.stringify([profile, club_id]))).size === choices.length) {
      return { kind: 'choose', choices };
    }
  }
  if (
    row.optics_status === 'original_fit_reproduced' &&
    typeof row.optics_candidate_json === 'string' &&
    row.optics_candidate_json.length <= 64 * 1024 &&
    typeof row.saved_optics_sha256 === 'string' &&
    /^[a-f0-9]{64}$/.test(row.saved_optics_sha256) &&
    verifiedCount(row.fit_images, 10) &&
    verifiedCount(row.validation_images, 3)
  ) {
    const candidate: unknown = JSON.parse(row.optics_candidate_json);
    if (
      verifiedShape(candidate) &&
      candidate.geometry === null &&
      'physically_validated' in candidate &&
      candidate.physically_validated === false &&
      'metric_impact_ready' in candidate &&
      candidate.metric_impact_ready === false &&
      typeof candidate.recording_id === 'string' &&
      candidate.recording_id.length > 0 &&
      typeof candidate.candidate_sha256 === 'string' &&
      /^[a-f0-9]{64}$/.test(candidate.candidate_sha256) &&
      sameOpticsCamera(candidate, camera.identity, camera.mode)
    ) {
      return { kind: 'verified', candidate, fitImages: row.fit_images, validationImages: row.validation_images };
    }
  }
  throw new Error('The backup did not provide verified optics for this exact camera mode.');
}
