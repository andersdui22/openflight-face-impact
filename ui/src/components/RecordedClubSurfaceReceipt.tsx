import type { RecordedSurfaceReceipt } from '../utils/recordedClubSurfaceReceipts';
import { RecordedSurfaceSamplePreview } from './RecordedSurfaceSamplePreview';

export function RecordedClubSurfaceReceipt({ review }: { review: RecordedSurfaceReceipt }) {
  return (
    <details aria-label="Saved recorded surface review">
      <summary>Open saved surface review</summary>
      <p>
        {review.surface === 'planar' ? 'Planar' : 'Curved'} surface · {review.fitIndexes.length} fitting and{' '}
        {review.checkIndexes.length} separate check frames. This saved review does not certify physical accuracy.
      </p>
      <RecordedSurfaceSamplePreview data={review.preview} />
    </details>
  );
}
