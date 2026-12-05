import { readClubBag, guestId, type NamedClub } from './realShotNamedClubStore';

const DATABASE = 'openflight.local-visual-club-mesh';
const STORE = 'visual-meshes';
export const MAX_VISUAL_MESH_BYTES = 8 * 1024 * 1024;
type ClubKey = Pick<NamedClub, 'id' | 'playerId'>;
export type SavedVisualMesh = {
  sourceSha256: string;
  file: File;
};

function clubKey(club: ClubKey): [string, string] {
  return [club.playerId, club.id];
}

function requireNamedClub(club: ClubKey) {
  const { players, profiles } = readClubBag();
  if (
    club.playerId === guestId ||
    !players.some(({ id }) => id === club.playerId) ||
    !profiles.some(({ id, playerId }) => id === club.id && playerId === club.playerId)
  ) {
    throw new Error('Choose a saved club belonging to a named player.');
  }
}

function openVisualLibrary(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onblocked = () => reject(new Error('Close other OpenFlight windows and try again.'));
    request.onerror = () => reject(new Error('Saved visual files are unavailable.'));
    request.onsuccess = () => resolve(request.result);
  });
}

async function transaction<T>(mode: IDBTransactionMode, action: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const database = await openVisualLibrary();
  try {
    return await new Promise<T>((resolve, reject) => {
      const job = database.transaction(STORE, mode);
      const request = action(job.objectStore(STORE));
      job.oncomplete = () => resolve(request.result);
      job.onabort = job.onerror = () =>
        reject(new Error('The saved visual file could not be accessed. Check available local storage.'));
    });
  } finally {
    database.close();
  }
}

export async function savedVisualMesh(club: ClubKey): Promise<SavedVisualMesh | undefined> {
  requireNamedClub(club);
  const saved = await transaction<unknown>('readonly', (store) => store.get(clubKey(club)));
  if (saved === undefined) return undefined;
  const candidate = saved as Partial<SavedVisualMesh>;
  if (
    !candidate ||
    typeof candidate.sourceSha256 !== 'string' ||
    !/^[a-f0-9]{64}$/.test(candidate.sourceSha256) ||
    !(candidate.file instanceof File) ||
    candidate.file.size < 1 ||
    candidate.file.size > MAX_VISUAL_MESH_BYTES
  )
    throw new Error('Saved visual file is invalid. Open the original model and replace this copy.');
  return { file: candidate.file, sourceSha256: candidate.sourceSha256 };
}

export async function rememberVisualMesh(club: ClubKey, file: File, sourceSha256: string) {
  requireNamedClub(club);
  if (!file.size || file.size > MAX_VISUAL_MESH_BYTES || !/^[a-f0-9]{64}$/.test(sourceSha256)) {
    throw new Error('Only a reviewed, nonempty visual file up to 8 MiB can be saved.');
  }
  await transaction('readwrite', (store) => store.put({ file, sourceSha256 }, clubKey(club)));
}

export async function forgetVisualMesh(club: ClubKey) {
  await transaction('readwrite', (store) => store.delete(clubKey(club)));
}
