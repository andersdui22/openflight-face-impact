import type { ClubCatalogDetails } from './clubCatalogDetails';
import type { ClubMarkerProfile } from '../components/RealShotClubProfiles';
import type { LiveMetricMeasurements } from '../components/RealShotLiveMetricSetup';
import type { MarkerGeometrySidecar } from '../components/RealShotMarkerGeometryReview';
import type { RecordedSurfaceReceipt } from './recordedClubSurfaceReceipts';

export type RegistrationReview = {
  mesh_sha256: string;
  fit_rms_mm: number;
  fit_max_error_mm: number;
  held_out_rms_mm: number;
  held_out_max_error_mm: number;
  face_handedness?: 'left' | 'right' | null;
  physically_validated: false;
  metric_impact_ready: false;
};

type ScanCandidate = {
  schema: 'openflight-studio-registration-candidate-v1';
  profileBinding: string;
  reviewedInput: string;
  review: RegistrationReview;
};

export type NamedClub = ClubMarkerProfile & {
  id: string;
  playerId: string;
  marker_geometry_review?: MarkerGeometrySidecar;
  recorded_surface_reviews?: RecordedSurfaceReceipt[];
  retained_live_measurements?: LiveMetricMeasurements;
  studio_registration_candidate?: ScanCandidate;
};
export function sameOrderedMarkerReference(a: ClubMarkerProfile['reference_px'], b: ClubMarkerProfile['reference_px']) {
  return a.length === b.length && a.every(([x, y], i) => x === b[i][0] && y === b[i][1]);
}

export function liveSetupAfterProfileEdit(current: NamedClub | undefined, reviewChanged: boolean) {
  const prior = current?.live_metric_setup;
  const retained = current?.retained_live_measurements;
  if (!reviewChanged || !prior) return { live_metric_setup: prior, retained_live_measurements: retained };
  const { face_reference, face_handedness, ball_radius_mm, ball_radius_source } = prior;
  // Measurements describe the physical club; the binding describes one particular image reference.
  return {
    live_metric_setup: undefined,
    retained_live_measurements: {
      face_reference,
      ...(face_handedness && { face_handedness }),
      ball_radius_mm,
      ball_radius_source,
    },
  };
}

export type Player = { id: string; name: string };
export type TrainingClub = { id: string; playerId: string; club: string; club_details?: ClubCatalogDetails };
export type NamedClubBag = { players: Player[]; profiles: NamedClub[]; uncalibrated?: TrainingClub[] };

const oldKey = 'openflight.face-impact.club-marker-profiles.v1';
export const clubBagKey = 'openflight.face-impact.player-club-profiles.v2';
export const defaultPlayer = { id: 'default', name: 'Default player' };
export const guestId = 'guest';
const clubBagEvent = 'openflight:named-club-bag-changed';

export function readClubBag(): NamedClubBag {
  try {
    const saved: NamedClubBag | null = JSON.parse(localStorage.getItem(clubBagKey) ?? 'null');
    if (saved && Array.isArray(saved.players) && saved.players.length && Array.isArray(saved.profiles)) return saved;
    const legacy: unknown = JSON.parse(localStorage.getItem(oldKey) ?? '[]');
    return {
      players: [defaultPlayer],
      profiles: Array.isArray(legacy)
        ? legacy
            .filter((entry) => entry?.mode && Array.isArray(entry.reference_px))
            .map((entry, index) => ({ ...entry, id: `legacy-${index}`, playerId: defaultPlayer.id }))
        : [],
    };
  } catch {
    return { players: [defaultPlayer], profiles: [] };
  }
}

export function observeClubBag(update: () => void) {
  function fromOtherWindow(event: StorageEvent) {
    if (event.key === clubBagKey || event.key === null) update();
  }
  window.addEventListener(clubBagEvent, update);
  window.addEventListener('storage', fromOtherWindow);
  return () => {
    window.removeEventListener(clubBagEvent, update);
    window.removeEventListener('storage', fromOtherWindow);
  };
}

export function writeClubBag(bag: NamedClubBag) {
  localStorage.setItem(clubBagKey, JSON.stringify(bag));
  window.dispatchEvent(new Event(clubBagEvent));
}

function registrationBinding(profile: NamedClub) {
  return JSON.stringify([
    profile.playerId,
    profile.id,
    profile.camera_identity,
    Object.entries(profile.mode).sort(([a], [b]) => a.localeCompare(b)),
    profile.reference_px,
    profile.calibration_json,
    profile.marker_geometry_review,
    profile.live_metric_setup,
  ]);
}

export function isRegistrationReview(result: unknown, digest: string): result is RegistrationReview {
  if (!result || typeof result !== 'object' || typeof digest !== 'string' || !/^[a-f0-9]{64}$/.test(digest))
    return false;
  const value = result as Partial<RegistrationReview>;
  return (
    value.mesh_sha256 === digest &&
    value.physically_validated === false &&
    value.metric_impact_ready === false &&
    [undefined, null, 'left', 'right'].includes(value.face_handedness) &&
    [value.fit_rms_mm, value.fit_max_error_mm, value.held_out_rms_mm, value.held_out_max_error_mm].every(
      (number) => typeof number === 'number' && Number.isFinite(number) && number >= 0
    )
  );
}

export function currentScanCandidate(profile: NamedClub, mesh?: string): ScanCandidate | undefined {
  const candidate = profile.studio_registration_candidate;
  if (
    profile.playerId === guestId ||
    candidate?.schema !== 'openflight-studio-registration-candidate-v1' ||
    candidate.profileBinding !== registrationBinding(profile) ||
    !isRegistrationReview(candidate.review, mesh ?? candidate.review?.mesh_sha256)
  )
    return undefined;
  return candidate;
}

export function saveRegistrationCandidate(snapshot: NamedClub, reviewedInput: string, review: RegistrationReview) {
  const latest = readClubBag();
  const current = latest.profiles.find((item) => item.id === snapshot.id && item.playerId === snapshot.playerId);
  if (!current || current.playerId === guestId || !latest.players.some((player) => player.id === current.playerId)) {
    throw new Error('Choose a saved club belonging to a named player.');
  }
  if (JSON.stringify(current) !== JSON.stringify(snapshot)) {
    throw new Error('The saved club changed. Select the club again before saving this review.');
  }
  if (reviewedInput.length > 32768) throw new Error('The scan review is too large to save to a club.');
  const input = JSON.parse(reviewedInput);
  if (input?.confirmed_pairs !== true || !isRegistrationReview(review, input?.mesh_sha256)) {
    throw new Error('Review the exact current mesh before saving a candidate.');
  }
  const { mesh_sha256, fit_rms_mm, fit_max_error_mm, held_out_rms_mm, held_out_max_error_mm } = review;
  const updated: NamedClub = {
    ...current,
    studio_registration_candidate: {
      schema: 'openflight-studio-registration-candidate-v1',
      profileBinding: registrationBinding(current),
      reviewedInput,
      review: {
        mesh_sha256,
        fit_rms_mm,
        fit_max_error_mm,
        held_out_rms_mm,
        held_out_max_error_mm,
        physically_validated: false,
        metric_impact_ready: false,
      },
    },
  };
  writeClubBag({ ...latest, profiles: latest.profiles.map((item) => (item === current ? updated : item)) });
}
