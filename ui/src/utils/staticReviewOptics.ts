import type { OpticsCandidate } from '../components/RealShotCalibration';
import { verifiedShape } from './savedOpticsCatalog';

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

function readAll(storage: Pick<Storage, 'getItem'>): OpticsCandidate[] {
  const raw = storage.getItem(key);
  if (raw === null) return [];
  if (byteLength(raw) > maxCandidates * maxCandidateBytes + 256)
    throw new Error('The saved static optics inventory is too large.');
  const packet = JSON.parse(raw);
  if (
    packet?.version !== 1 ||
    !Array.isArray(packet.optics) ||
    packet.optics.length > maxCandidates ||
    !packet.optics.every(isStaticReviewOptics) ||
    new Set(packet.optics.map((row: OpticsCandidate) => row.candidate_sha256)).size !== packet.optics.length
  )
    throw new Error('The saved static optics inventory is unreadable. Its previous data has not been changed.');
  return packet.optics;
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
