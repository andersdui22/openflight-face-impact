import type { ClubMarkerProfile } from '../components/RealShotClubProfiles';
import { parseClubCatalogDetails } from './clubCatalogDetails';
import type { TrainingClub } from './realShotNamedClubStore';

type NamedPlayer = { id: string; name: string };
type NamedClub = ClubMarkerProfile & { id: string; playerId: string };
type ClubReference = Omit<NamedClub, 'calibration_json'>;
export type ProfileBag = { players: NamedPlayer[]; profiles: NamedClub[]; uncalibrated?: TrainingClub[] };
export type ProfileBackup = {
  schema: 'openflight-named-profile-backup-v1';
  players: NamedPlayer[];
  profiles: ClubReference[];
  uncalibrated?: TrainingClub[];
};
type Conflict = { kind: 'player' | 'club'; id: string; cause: 'matching_name' | 'different_value' | 'owner_conflict' };
const schema = 'openflight-named-profile-backup-v1';
export const MAX_BACKUP_BYTES = 1024 * 1024;
const modeKeys = ['width', 'height', 'format', 'pixel_format', 'numerator', 'denominator', 'fps'] as const;

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Expected a profile backup object.');
  return value as Record<string, unknown>;
}

function exactKeys(value: Record<string, unknown>, keys: readonly string[]) {
  if (Object.keys(value).some((key) => !keys.includes(key))) throw new Error('Unknown profile backup field.');
}

function text(value: unknown, limit: number) {
  if (
    typeof value !== 'string' ||
    !value.trim() ||
    value.length > limit ||
    [...value].some((character) => character.charCodeAt(0) < 32 || character.charCodeAt(0) === 127)
  ) {
    throw new Error('Invalid profile backup text.');
  }
  return value;
}

function integer(value: unknown, max: number) {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value <= 0 || value > max) {
    throw new Error('Invalid camera mode in profile backup.');
  }
  return value;
}

function backupMode(value: unknown) {
  const input = record(value);
  exactKeys(input, modeKeys);
  const width = integer(input.width, 1920);
  const height = integer(input.height, 1080);
  if ((input.numerator === undefined) !== (input.denominator === undefined)) {
    throw new Error('An exact camera frame rate needs both numerator and denominator.');
  }
  const mode: ClubMarkerProfile['mode'] = { width, height };
  for (const key of ['format', 'numerator', 'denominator'] as const) {
    if (input[key] !== undefined) mode[key] = integer(input[key], 0xffffffff);
  }
  if (input.pixel_format !== undefined) {
    const format = text(input.pixel_format, 8);
    if (!['NV12', 'YUY2', 'MJPG', 'GRAY8'].includes(format)) throw new Error('Unsupported recorded pixel format.');
    mode.pixel_format = format;
  }
  if (input.fps !== undefined) {
    if (typeof input.fps !== 'number' || !Number.isFinite(input.fps) || input.fps <= 0 || input.fps > 1024) {
      throw new Error('Invalid camera frame rate in profile backup.');
    }
    mode.fps = input.fps;
  }
  return mode;
}

function player(value: unknown): NamedPlayer {
  const input = record(value);
  exactKeys(input, ['id', 'name']);
  const result = { id: text(input.id, 128), name: text(input.name, 80) };
  if (result.id === 'guest' || result.name.trim().toLowerCase() === 'guest')
    throw new Error('Guest profiles are not backed up.');
  return result;
}

function club(value: unknown): ClubReference {
  const input = record(value);
  exactKeys(input, ['id', 'playerId', 'club', 'reference_px', 'camera_identity', 'mode', 'club_details']);
  const mode = backupMode(input.mode);
  if (!Array.isArray(input.reference_px) || ![4, 5].includes(input.reference_px.length)) {
    throw new Error('Expected four or five backup marker references.');
  }
  const points = input.reference_px.map((point): [number, number] => {
    if (!Array.isArray(point) || point.length !== 2) throw new Error('Invalid backup marker reference.');
    const [x, y] = point;
    if (
      ![x, y].every((v) => typeof v === 'number' && Number.isFinite(v)) ||
      x < 0 ||
      x >= mode.width ||
      y < 0 ||
      y >= mode.height
    ) {
      throw new Error('Backup marker reference is outside the camera mode.');
    }
    return [x, y];
  });
  if (new Set(points.map((point) => point.join(','))).size !== points.length) {
    throw new Error('Backup marker references must be distinct.');
  }
  const details = parseClubCatalogDetails(input.club_details);
  return {
    ...(details && { club_details: details }),
    id: text(input.id, 128),
    playerId: text(input.playerId, 128),
    club: text(input.club, 80),
    camera_identity: text(input.camera_identity, 2048),
    mode,
    reference_px: points,
  };
}

function trainingClub(value: unknown): TrainingClub {
  const input = record(value);
  exactKeys(input, ['id', 'playerId', 'club', 'club_details']);
  const details = parseClubCatalogDetails(input.club_details);
  return {
    id: text(input.id, 128),
    playerId: text(input.playerId, 128),
    club: text(input.club, 80),
    ...(details && { club_details: details }),
  };
}

function trainingName(row: TrainingClub) {
  return JSON.stringify([row.playerId, row.club.trim().toLowerCase()]);
}

function comparableMode(mode: ClubMarkerProfile['mode']) {
  return Object.entries(mode).sort(([x], [y]) => (x < y ? -1 : x > y ? 1 : 0));
}

function nameKey(profile: ClubReference) {
  return JSON.stringify([
    profile.playerId,
    profile.camera_identity,
    comparableMode(profile.mode),
    profile.club.trim().toLowerCase(),
  ]);
}

function unique<T>(rows: T[], key: (row: T) => string) {
  if (new Set(rows.map(key)).size !== rows.length) throw new Error('Duplicate profile identity or name in backup.');
}

function validate(value: unknown): ProfileBackup {
  const input = record(value);
  exactKeys(input, ['schema', 'players', 'profiles', 'uncalibrated']);
  if (input.schema !== schema || !Array.isArray(input.players) || !Array.isArray(input.profiles)) {
    throw new Error('Unknown named profile backup version.');
  }
  if (input.uncalibrated !== undefined && !Array.isArray(input.uncalibrated))
    throw new Error('Invalid uncalibrated club list.');
  const rows = input.uncalibrated ?? [];
  if (input.players.length > 250 || input.profiles.length + rows.length > 1000)
    throw new Error('Named profile backup is too large.');
  const players = input.players.map(player);
  const profiles = input.profiles.map(club);
  const uncalibrated = rows.map(trainingClub);
  unique(players, (row) => row.id);
  unique(players, (row) => row.name.trim().toLowerCase());
  unique([...profiles, ...uncalibrated], (row) => row.id);
  unique(profiles, nameKey);
  unique(uncalibrated, trainingName);
  const calibratedNames = new Set(profiles.map(trainingName));
  if (uncalibrated.some((row) => calibratedNames.has(trainingName(row))))
    throw new Error('The same club is listed with and without calibration.');
  const owners = new Set(players.map((row) => row.id));
  if ([...profiles, ...uncalibrated].some((row) => !owners.has(row.playerId)))
    throw new Error('Backup club has no named player.');
  return { schema, players, profiles, ...(uncalibrated.length && { uncalibrated }) };
}

export function encodeNamedProfileBackup(bag: ProfileBag): string {
  const players = bag.players.filter((row) => row.id !== 'guest').map(({ id, name }) => ({ id, name }));
  const profiles = bag.profiles.filter((row) => row.playerId !== 'guest').map(referenceOnly);
  const uncalibrated = bag.uncalibrated
    ?.filter((row) => row.playerId !== 'guest')
    .map(({ id, playerId, club: name, club_details }) => ({ id, playerId, club: name, club_details }));
  const result = JSON.stringify(validate({ schema, players, profiles, uncalibrated }));
  if (new TextEncoder().encode(result).length > MAX_BACKUP_BYTES) throw new Error('Named profile backup is too large.');
  return result;
}

export function parseNamedProfileBackup(input: string): ProfileBackup {
  if (new TextEncoder().encode(input).length > MAX_BACKUP_BYTES) throw new Error('Named profile backup is too large.');
  return validate(JSON.parse(input));
}

function referenceOnly({
  id,
  playerId,
  club: name,
  camera_identity,
  mode,
  reference_px,
  club_details,
}: NamedClub): ClubReference {
  return { id, playerId, club: name, camera_identity, mode, reference_px, club_details };
}

function sameReference(a: ClubReference, b: ClubReference) {
  return (
    JSON.stringify([nameKey(a), a.club, a.reference_px, a.club_details]) ===
    JSON.stringify([nameKey(b), b.club, b.reference_px, b.club_details])
  );
}

export function planNamedProfileRestore(current: ProfileBag, backup: ProfileBackup) {
  const input = validate(backup);
  const players = [...current.players];
  const profiles = [...current.profiles];
  const uncalibrated = [...(current.uncalibrated ?? [])];
  const conflicts: Conflict[] = [];
  const blockedOwners = new Set<string>();
  let unchanged = 0;
  for (const row of input.players) {
    const sameId = players.find((entry) => entry.id === row.id);
    const sameName = players.some((entry) => entry.name.trim().toLowerCase() === row.name.trim().toLowerCase());
    if (sameId?.name === row.name) unchanged += 1;
    else if (sameId || sameName) {
      conflicts.push({ kind: 'player', id: row.id, cause: sameId ? 'different_value' : 'matching_name' });
      blockedOwners.add(row.id);
    } else players.push(row);
  }
  for (const row of input.profiles) {
    const sameId = profiles.find((entry) => entry.id === row.id);
    const draftId = uncalibrated.some((entry) => entry.id === row.id);
    const sameName =
      profiles.some((entry) => nameKey(entry) === nameKey(row)) ||
      uncalibrated.some((entry) => trainingName(entry) === trainingName(row));
    if (blockedOwners.has(row.playerId)) conflicts.push({ kind: 'club', id: row.id, cause: 'owner_conflict' });
    else if (sameId && sameReference(row, sameId)) unchanged += 1;
    else if (sameId || draftId || sameName)
      conflicts.push({ kind: 'club', id: row.id, cause: sameId || draftId ? 'different_value' : 'matching_name' });
    else profiles.push(row);
  }
  for (const row of input.uncalibrated ?? []) {
    const same = uncalibrated.find((entry) => entry.id === row.id);
    const identityUsed = same || profiles.some((entry) => entry.id === row.id);
    const nameUsed = [...profiles, ...uncalibrated].some((entry) => trainingName(entry) === trainingName(row));
    if (blockedOwners.has(row.playerId)) conflicts.push({ kind: 'club', id: row.id, cause: 'owner_conflict' });
    else if (
      same?.playerId === row.playerId &&
      same.club === row.club &&
      JSON.stringify(same.club_details) === JSON.stringify(row.club_details)
    )
      unchanged += 1;
    else if (identityUsed || nameUsed)
      conflicts.push({ kind: 'club', id: row.id, cause: identityUsed ? 'different_value' : 'matching_name' });
    else uncalibrated.push(row);
  }
  return {
    next: { players, profiles, ...(uncalibrated.length && { uncalibrated }) },
    conflicts,
    unchanged,
    playersToAdd: players.length - current.players.length,
    clubsToAdd: profiles.length - current.profiles.length + uncalibrated.length - (current.uncalibrated?.length ?? 0),
  };
}
