import { useEffect, useState } from 'react';
import { clubCalibrationProgress, type SurfaceState } from '../utils/clubCalibrationProgress';
import { savedRecordedSurfaceReview, type RecordedSurfaceReceipt } from '../utils/recordedClubSurfaceReceipts';
import type { NamedClub } from '../utils/realShotNamedClubStore';
import type { SavedMarkerReviewStatus } from '../hooks/useSavedMarkerReviewStatus';
import { RecordedClubSurfaceReceipt } from './RecordedClubSurfaceReceipt';

export function ClubCalibrationProgress({
  club,
  activeIdentity,
  activeMode,
  allClubs,
  marker,
  unsaved,
  onOpenCalibration,
  locked,
}: {
  club?: NamedClub;
  activeIdentity?: string;
  activeMode?: NamedClub['mode'];
  allClubs: readonly NamedClub[];
  marker: SavedMarkerReviewStatus;
  unsaved: boolean;
  onOpenCalibration?: () => void;
  locked: boolean;
}) {
  const [checked, setChecked] = useState<{ club: NamedClub; review?: RecordedSurfaceReceipt; state: SurfaceState }>();
  useEffect(() => {
    if (!club || !club.recorded_surface_reviews?.length) return;
    let active = true;
    savedRecordedSurfaceReview(club)
      .then(({ review, hasPrior }) => {
        if (active) setChecked({ club, review, state: review ? 'saved' : hasPrior ? 'stale' : 'unavailable' });
      })
      .catch(() => {
        if (active) setChecked({ club, state: 'unavailable' });
      });
    return () => {
      active = false;
    };
  }, [club]);
  const current = checked?.club === club ? checked : undefined;
  const surface = club?.recorded_surface_reviews?.length ? (current?.state ?? 'checking') : 'missing';
  const progress = clubCalibrationProgress({ club, activeIdentity, activeMode, allClubs, marker, surface, unsaved });

  return (
    <section className="club-calibration-progress" aria-label="Club calibration progress">
      <h3>Club calibration progress{club && ` · ${club.club}`}</h3>
      <dl>
        {(
          [
            ['Camera optics', progress.optics],
            ['Marker geometry', progress.marker],
            ['Striking surface', progress.surface],
          ] as const
        ).map(([label, stage]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd data-calibration-tone={stage.tone}>{stage.label}</dd>
          </div>
        ))}
      </dl>
      <p aria-live="polite">
        <strong>Next step:</strong> {progress.next}
      </p>
      {club && (
        <p>
          {club.reference_px.length} saved 2D reference points.{' '}
          {club.live_metric_setup
            ? 'A separate live setup is saved.'
            : club.retained_live_measurements
              ? 'Previous physical measurements are retained.'
              : 'No live setup is saved.'}
        </p>
      )}
      <p>These checks do not establish physical strike-point accuracy.</p>
      {current?.review && <RecordedClubSurfaceReceipt review={current.review} />}
      {onOpenCalibration && (
        <button type="button" disabled={locked} onClick={onOpenCalibration}>
          Open Calibration Center
        </button>
      )}
    </section>
  );
}
