import { useState, type FormEvent } from 'react';
import {
  reviewLocalClubStudioFace,
  type ClubStudioFaceCandidate,
  type ClubStudioFaceInput,
  type MeshScaleInput,
} from '../services/clubStudioMesh';
import type { MeshPoint } from './clubStudioPreview';
import ClubStudioOutlineReview from './ClubStudioOutlineReview';

type Props = {
  centre?: MeshPoint;
  toe?: MeshPoint;
  top?: MeshPoint;
  outward: MeshPoint | null;
  fit: MeshPoint[];
  heldOut: MeshPoint[];
  perimeter: MeshPoint[];
  sourceSha256: string;
  scale: MeshScaleInput | null;
};
type Result = { key: string; candidate?: ClubStudioFaceCandidate; error?: string };

function FaceCandidateResult({ result }: { result: ClubStudioFaceCandidate }) {
  return (
    <div>
      <p>
        Model-only candidate: {result.surface === 'planar' ? 'planar' : 'curved (bulge and roll)'}. Fit RMS:{' '}
        {result.fit_rms_mm.toPrecision(4)} mm. Held-out maximum: {result.held_out_max_error_mm.toPrecision(4)} mm{' '}
        (entered limit {result.max_error_mm} mm).
      </p>
      {result.bulge_radius_mm !== null && result.roll_radius_mm !== null && (
        <p>
          Candidate bulge radius {result.bulge_radius_mm.toPrecision(4)} mm; roll radius{' '}
          {result.roll_radius_mm.toPrecision(4)} mm.
        </p>
      )}
      <dl>
        {['Toe axis', 'Top axis', 'Outward axis'].map((label, index) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>
              {(index === 0 && result.anatomical_toe_in_source_coordinates
                ? result.anatomical_toe_in_source_coordinates
                : result.axes_in_source_coordinates[index]
              )
                .map((axis) => axis.toFixed(4))
                .join(', ')}
            </dd>
          </div>
        ))}
      </dl>
      <p>
        {result.fit_count} fit points, {result.held_out_count} separate held-out points from this same mesh.
      </p>
    </div>
  );
}

export default function ClubStudioFaceReview({
  centre,
  toe,
  top,
  outward,
  fit,
  heldOut,
  perimeter,
  sourceSha256,
  scale,
}: Props) {
  const [surface, setSurface] = useState<ClubStudioFaceInput['surface'] | ''>('');
  const [hand, setHand] = useState<ClubStudioFaceInput['face_handedness']>();
  const [confirmed, setConfirmed] = useState('');
  const [result, setResult] = useState<Result | null>(null);
  const [pending, setPending] = useState(false);

  const input: ClubStudioFaceInput | null =
    centre && toe && top && outward && scale && fit.length >= 8 && heldOut.length >= 4 && surface
      ? {
          surface,
          ...(hand && { face_handedness: hand }),
          axes: { centre, toe, top, view_outward: outward },
          scale,
          fit,
          held_out: heldOut,
          confirmed_review: true,
        }
      : null;
  const key = input ? JSON.stringify(input) : '';
  const ready = Boolean(key && confirmed === key);
  const displayed = ready && result?.key === key ? result : null;
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!input || !ready || pending) return;
    setPending(true);
    setResult(null);
    try {
      setResult({ key, candidate: await reviewLocalClubStudioFace(input) });
    } catch (error) {
      setResult({ key, error: error instanceof Error ? error.message : 'Face candidate unavailable.' });
    } finally {
      setPending(false);
    }
  };

  return (
    <details aria-label="Face candidate review" className="club-studio-scale-review">
      <summary className="club-studio-title">Review face axes and surface (optional)</summary>
      <p className="club-studio-note">
        This review checks a model surface, not the real face or a camera calibration. Held-out points must not define
        the fit, axes or scale. Use different parts of the striking surface for both sets.
      </p>
      <p className="club-studio-note">
        {!scale && 'First complete the two-span scale review. '}
        {!(centre && toe && top) && 'Pick Face centre, Toe edge and Top edge. '}
        {!outward && 'Confirm the strike side from the preview. '}
        Fit: {fit.length} (at least 8). Held-out: {heldOut.length} (at least 4).
      </p>
      <form onSubmit={(event) => void submit(event)}>
        <label className="club-studio-label">
          Face surface
          <select
            value={surface}
            onChange={(event) => {
              const choice = event.currentTarget.value;
              setSurface(choice === 'planar' || choice === 'curved' ? choice : '');
            }}
          >
            <option value="">Choose the face type</option>
            <option value="planar">Planar</option>
            <option value="curved">Curved (bulge and roll)</option>
          </select>
        </label>
        <label className="club-studio-label">
          Physical club handedness
          <select
            value={hand ?? ''}
            disabled={pending}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setHand(value === 'right' || value === 'left' ? value : undefined);
            }}
          >
            <option value="">Not specified (existing convention)</option>
            <option value="right">Right-handed club</option>
            <option value="left">Left-handed club</option>
          </select>
        </label>
        <label className="club-studio-label">
          <input
            type="checkbox"
            disabled={!input || pending}
            checked={ready}
            onChange={(event) => setConfirmed(event.currentTarget.checked ? key : '')}
          />
          I confirmed the strike side and kept the held-out points separate.
        </label>
        <button type="submit" disabled={!ready || pending}>
          Check face candidate
        </button>
        <div role="status">
          {pending ? 'Reviewing face candidate…' : displayed?.error}
          {displayed?.candidate && <FaceCandidateResult result={displayed.candidate} />}
        </div>
      </form>
      {input && displayed?.candidate && (
        <ClubStudioOutlineReview input={input} sourceSha256={sourceSha256} perimeter={perimeter} />
      )}
    </details>
  );
}
