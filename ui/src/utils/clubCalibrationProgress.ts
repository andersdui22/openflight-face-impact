import type { NamedClub } from './realShotNamedClubStore';
import { sameOpticsCamera, savedOpticsCatalog } from './savedOpticsCatalog';
import type { SavedMarkerReviewStatus } from '../hooks/useSavedMarkerReviewStatus';

type Tone = 'ready' | 'review' | 'missing';
type Stage = { label: string; tone: Tone };
export type SurfaceState = 'missing' | 'checking' | 'saved' | 'stale' | 'unavailable';

type Input = {
  club?: NamedClub;
  activeIdentity?: string;
  activeMode?: NamedClub['mode'];
  allClubs: readonly NamedClub[];
  marker: SavedMarkerReviewStatus;
  surface: SurfaceState;
  unsaved: boolean;
};

function assessOptics({ club, activeIdentity, activeMode, allClubs }: Input) {
  const attached = club && savedOpticsCatalog([club])[0];
  const reusable = savedOpticsCatalog(allClubs).filter(
    (candidate) => candidate.geometry === null && sameOpticsCamera(candidate, activeIdentity, activeMode)
  );
  if (attached && (!activeIdentity || !activeMode)) {
    return { label: 'Saved for this club; current camera mode not checked', tone: 'review' } as const;
  }
  if (attached && !sameOpticsCamera(attached, activeIdentity, activeMode)) {
    return { label: 'Saved for another camera or mode', tone: 'review' } as const;
  }
  if (attached) return { label: 'Saved optics match this camera and mode', tone: 'ready' } as const;
  if (reusable.length > 0) return { label: 'Compatible saved optics available', tone: 'review' } as const;
  if (club?.calibration_json) return { label: 'Attached optics need checking', tone: 'review' } as const;
  return { label: 'No compatible saved optics found', tone: 'missing' } as const;
}

const markerStages: Record<SavedMarkerReviewStatus, Stage> = {
  missing: { label: 'No saved marker geometry review', tone: 'missing' },
  checking: { label: 'Checking saved marker geometry', tone: 'review' },
  matches: { label: 'Saved geometry matches this club; review only', tone: 'review' },
  stale: { label: 'Saved geometry no longer matches the reference or optics', tone: 'review' },
  unavailable: { label: 'Saved geometry is retained; compatibility could not be checked', tone: 'review' },
};

const surfaceStages: Record<SurfaceState, Stage> = {
  missing: { label: 'No saved surface review', tone: 'missing' },
  checking: { label: 'Checking the saved surface review', tone: 'review' },
  saved: { label: 'Saved surface review matches; not used for live measurements', tone: 'review' },
  stale: { label: 'Saved surface review is retained but no longer matches', tone: 'review' },
  unavailable: { label: 'Saved surface review is retained; compatibility could not be checked', tone: 'review' },
};

export function clubCalibrationProgress(input: Input) {
  const { club, activeIdentity, activeMode, marker, surface, unsaved } = input;
  const optics = assessOptics(input);
  let next = club?.live_metric_setup
    ? 'For live measurements, validate physical accuracy with an independent strike reference.'
    : 'Finish the live setup before testing with an independent strike reference. Keep these saved reviews.';
  if (!club) next = 'Select a saved club, or save the marker reference for a new club.';
  else if (!activeIdentity || !activeMode)
    next = 'Connect the saved camera or open a matching recording. Keep the saved optics.';
  else if (
    club.camera_identity !== activeIdentity ||
    Object.keys(club.mode).length !== Object.keys(activeMode).length ||
    !Object.entries(club.mode).every(([key, value]) => Object.hasOwn(activeMode, key) && activeMode[key] === value)
  )
    next = 'Switch back to this club’s saved camera and mode before deciding what needs recalibration.';
  else if (unsaved) next = 'Save or discard the draft changes. They have not changed the existing calibration.';
  else if (optics.tone !== 'ready')
    next = 'Open Calibration Center and reuse compatible saved optics if available. Fit new optics only if needed.';
  else if (marker === 'missing' || marker === 'stale')
    next = 'Review the marker geometry for this club. Keep the matching camera optics.';
  else if (marker === 'checking' || marker === 'unavailable' || surface === 'checking' || surface === 'unavailable')
    next = 'Check that the desktop backend is connected. Keep the saved reviews while compatibility is checked.';
  else if (surface !== 'saved')
    next = 'Open the original club recording and review the striking surface for this club.';

  return { optics, marker: markerStages[marker], surface: surfaceStages[surface], next };
}
