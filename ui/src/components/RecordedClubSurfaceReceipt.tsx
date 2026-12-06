import { useEffect, useState } from 'react';
import { savedRecordedSurfaceReview, type RecordedSurfaceReceipt } from '../utils/recordedClubSurfaceReceipts';
import type { NamedClub } from '../utils/realShotNamedClubStore';
import { RecordedSurfaceSamplePreview } from './RecordedSurfaceSamplePreview';

export function RecordedClubSurfaceReceipt({ club }: { club: NamedClub }) {
  const [checked, setChecked] = useState<{
    club: NamedClub;
    review?: RecordedSurfaceReceipt;
    hasPrior: boolean;
  } | null>(null);
  useEffect(() => {
    let current = true;
    savedRecordedSurfaceReview(club)
      .then((result) => {
        if (current) setChecked({ club, ...result });
      })
      .catch(() => {
        if (current) setChecked({ club, hasPrior: !!club.recorded_surface_reviews?.length });
      });
    return () => {
      current = false;
    };
  }, [club]);
  if (checked?.club !== club || !checked.hasPrior) return null;
  if (!checked.review) return <p>Saved surface review is retained, but does not match the current calibration.</p>;
  const review = checked.review;
  return (
    <details aria-label="Saved recorded surface review">
      <summary>Saved surface review · Not used for live measurements</summary>
      <p>
        {review.surface === 'planar' ? 'Planar' : 'Curved'} surface · {review.fitIndexes.length} fitting and{' '}
        {review.checkIndexes.length} separate check frames. This saved review does not certify physical accuracy.
      </p>
      <RecordedSurfaceSamplePreview data={review.preview} />
    </details>
  );
}
