import { useState } from 'react';
import {
  reviewLocalClubStudioFace,
  type ClubStudioFaceInput,
  type ClubStudioOutlineCandidate,
} from '../services/clubStudioMesh';
import type { MeshPoint } from './clubStudioPreview';

type Props = {
  input: ClubStudioFaceInput;
  sourceSha256: string;
  perimeter: MeshPoint[];
};
type Review = { key: string; candidate?: ClubStudioOutlineCandidate; error?: string };

export default function ClubStudioOutlineReview({ input, sourceSha256, perimeter }: Props) {
  const [review, setReview] = useState<Review | null>(null);
  const [pending, setPending] = useState(false);
  const outline = { source_sha256: sourceSha256, perimeter };
  const key = JSON.stringify({ input, outline });
  const displayed = review?.key === key ? review : null;
  const result = displayed?.candidate;
  const submit = async () => {
    if (perimeter.length < 4 || pending) return;
    setPending(true);
    setReview(null);
    try {
      const { outline_review: candidate } = await reviewLocalClubStudioFace({ ...input, outline });
      if (candidate?.source_sha256 !== sourceSha256 || candidate.physically_validated !== false) {
        throw new Error('No outline review matches this mesh.');
      }
      setReview({ key, candidate });
    } catch (error) {
      setReview({ key, error: error instanceof Error ? error.message : 'Outline candidate unavailable.' });
    } finally {
      setPending(false);
    }
  };

  return (
    <section aria-label="Face outline review" className="club-studio-scale-review">
      <h3 className="club-studio-note">Optional striking-face outline</h3>
      <p className="club-studio-note">
        In Outline mode, pick 4 to 24 points in order around the striking-face edge. Use a convex outline without
        crossed or collinear edges. Use separate points from your face fit and check. The Face centre annotation is the
        proposed centre, not a measured face centre.
      </p>
      <button type="button" disabled={perimeter.length < 4 || pending} onClick={() => void submit()}>
        Check candidate outline
      </button>
      <div aria-live="polite">
        {pending ? 'Reviewing outline…' : displayed?.error}
        {result && (
          <>
            <p>
              Model-only outline candidate ({result.surface}), {result.vertex_count} manually picked vertices.
            </p>
            <p>
              Proposed centre (source XYZ):{' '}
              {result.proposed_centre_source_xyz.map((axis) => axis.toPrecision(4)).join(', ')}.
            </p>
            <p>
              Model chord extents: {result.heel_to_toe_chord_mm.toPrecision(4)} mm heel to toe ×{' '}
              {result.bottom_to_top_chord_mm.toPrecision(4)} mm bottom to top. Maximum perimeter residual:{' '}
              {result.max_perimeter_residual_mm.toPrecision(4)} mm.
            </p>
            <p className="club-studio-metadata">
              Mesh SHA-256: <code>{result.source_sha256}</code>
            </p>
            <p className="club-studio-note">Not a physical measurement or registered club boundary.</p>
          </>
        )}
      </div>
    </section>
  );
}
