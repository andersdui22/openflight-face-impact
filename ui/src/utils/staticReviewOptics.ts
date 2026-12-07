import type { OpticsCandidate } from '../components/RealShotCalibration';
import { sameOpticsCamera, verifiedShape } from './savedOpticsCatalog';

const key = 'openflight.face-impact.static-review-optics.v1';
const maxCandidateBytes = 64 * 1024;
const maxCandidates = 16;
const byteLength = (value: string) => new TextEncoder().encode(value).length;

export function isStaticReviewOptics(value: unknown): value is OpticsCandidate {
  return (
    verifiedShape(value) &&
    value.geometry === null &&
    typeof value.recording_id === 'string' &&
    /^[a-f0-9]{32}$/.test(value.recording_id) &&
    typeof value.candidate_sha256 === 'string' &&
    /^[a-f0-9]{64}$/.test(value.candidate_sha256) &&
    typeof value.camera_identity === 'string' &&
    value.camera_identity.trim().length > 0 &&
    typeof value.mode.pixel_format === 'string' &&
    Number.isSafeInteger(value.mode.width) &&
    Number.isSafeInteger(value.mode.height) &&
    byteLength(JSON.stringify(value)) <= maxCandidateBytes
  );
}

const maxInventoryBytes = maxCandidates * maxCandidateBytes + 256;
export const maxStaticOpticsBackupBytes = maxInventoryBytes + 128;
const backupSchema = 'openflight-static-review-optics-backup-v1';

function validateOptics(value: unknown): OpticsCandidate[] {
  if (
    !Array.isArray(value) ||
    value.length > maxCandidates ||
    !value.every(isStaticReviewOptics) ||
    new Set(value.map((row) => row.candidate_sha256)).size !== value.length
  )
    throw new Error('The saved static optics inventory is unreadable. Its previous data has not been changed.');
  return value;
}

function readAll(storage: Pick<Storage, 'getItem'>): OpticsCandidate[] {
  const raw = storage.getItem(key);
  if (raw === null) return [];
  if (byteLength(raw) > maxInventoryBytes) throw new Error('The saved static optics inventory is too large.');
  const packet = JSON.parse(raw);
  if (packet?.version !== 1) throw new Error('Unsupported static optics inventory version.');
  return validateOptics(packet.optics);
}

export function readStaticReviewOptics() {
  try {
    return readAll(window.localStorage);
  } catch {
    return [];
  }
}

export function saveStaticReviewOptics(value: OpticsCandidate) {
  if (!isStaticReviewOptics(value)) throw new Error('Fit a complete optics-only candidate before saving.');
  const storage = window.localStorage;
  const previous = readAll(storage);
  const known = previous.find((row) => row.candidate_sha256 === value.candidate_sha256);
  if (known) {
    if (JSON.stringify(value) !== JSON.stringify(known))
      throw new Error('The same optics fingerprint already has different saved contents. No data was replaced.');
    return previous;
  }
  if (previous.length >= maxCandidates)
    throw new Error('The static optics inventory is full. Existing optics were not replaced.');
  const optics = [...previous, value];
  storage.setItem(key, JSON.stringify({ version: 1, optics }));
  return optics;
}

export function exportStaticOpticsBackup() {
  const optics = readAll(window.localStorage);
  if (!optics.length) throw new Error('Save at least one static optics fit before exporting.');
  return JSON.stringify({ schema: backupSchema, optics });
}

function planStaticOpticsRestore(raw: string, previous: OpticsCandidate[]) {
  if (byteLength(raw) > maxStaticOpticsBackupBytes) throw new Error('The static optics backup is too large.');
  const packet = JSON.parse(raw);
  if (packet?.schema !== backupSchema) throw new Error('Choose an OpenFlight static camera optics backup.');
  const incoming = validateOptics(packet.optics);
  if (!incoming.length) throw new Error('The optics backup has no saved fits.');
  const existing = new Map(previous.map((candidate) => [candidate.candidate_sha256, candidate]));
  const additions: OpticsCandidate[] = [];
  for (const candidate of incoming) {
    const known = existing.get(candidate.candidate_sha256);
    if (!known) additions.push(candidate);
    else if (JSON.stringify(known) !== JSON.stringify(candidate))
      throw new Error('The backup conflicts with an existing optics fingerprint. No fits were changed.');
  }
  if (previous.length + additions.length > maxCandidates)
    throw new Error('The backup would exceed the local storage limit. No old fits were removed.');
  return { additions, identicalCount: incoming.length - additions.length };
}

export function previewStaticOpticsRestore(raw: string) {
  const previous = readAll(window.localStorage);
  return { raw, baseline: JSON.stringify(previous), ...planStaticOpticsRestore(raw, previous) };
}

export function restoreStaticOpticsBackup(preview: ReturnType<typeof previewStaticOpticsRestore>) {
  const storage = window.localStorage;
  const previous = readAll(storage);
  if (JSON.stringify(previous) !== preview.baseline)
    throw new Error('The local optics inventory changed after preview. Reopen the backup to review it again.');
  const { additions } = planStaticOpticsRestore(preview.raw, previous);
  if (!additions.length) return previous;
  const optics = [...previous, ...additions];
  storage.setItem(key, JSON.stringify({ version: 1, optics }));
  return optics;
}

export function staticOpticsForRecording(
  candidates: readonly OpticsCandidate[],
  recording: { id: string; identity?: { opened?: string }; mode: Record<string, unknown> }
) {
  return candidates.filter(
    (candidate) =>
      candidate.recording_id !== recording.id && sameOpticsCamera(candidate, recording.identity?.opened, recording.mode)
  );
}
