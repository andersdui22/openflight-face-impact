import { useEffect, useState } from 'react';
import { reviewLocalStudioSole, type StudioSoleResult, type BoundStudioSole } from '../services/clubStudioMesh';
import { groundSoleClubBinding, studioSoleMatchesClubAxes } from '../utils/groundSoleClubBinding';
import { currentScanCandidate, observeClubBag, readClubBag } from '../utils/realShotNamedClubStore';

export function ClubStudioSoleReview({
  file,
  meshSha,
  registration,
  frame,
  selected,
  selectable,
  onPick,
  onClear,
  onUse,
}: {
  file: File;
  meshSha: string;
  registration: object;
  frame: string;
  selected: number[];
  selectable: boolean;
  onPick: () => void;
  onClear: () => void;
  onUse?: (source: BoundStudioSole) => void;
}) {
  const key = selected.join(',');
  const [confirmed, setConfirmed] = useState('');
  const [outcome, setOutcome] = useState<{ key: string; result?: StudioSoleResult; error?: string }>();
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState('');
  const [used, setUsed] = useState('');
  const [clubBag, setClubBag] = useState(readClubBag);
  useEffect(() => observeClubBag(() => setClubBag(readClubBag())), []);
  const review = outcome?.key === key ? outcome : undefined;
  const sameRegistration = clubBag.profiles.filter(
    (club) =>
      club.calibration_json &&
      club.live_metric_setup &&
      currentScanCandidate(club, meshSha)?.reviewedInput === JSON.stringify(registration)
  );
  const compatible = sameRegistration.filter(
    (club) =>
      review?.result &&
      studioSoleMatchesClubAxes(club.live_metric_setup?.face_handedness, review.result.face_handedness)
  );

  async function submit() {
    if (!key || key !== confirmed || busy || !selectable) return;
    setOutcome(undefined);
    setBusy(true);
    try {
      const result = await reviewLocalStudioSole(file, {
        registration,
        measurement_frame_id: frame,
        triangle_indexes: selected,
        sole_patch_confirmed: true,
      });
      if (
        result?.schema !== 'openflight-studio-sole-review-v1' ||
        result.mesh_sha256 !== meshSha ||
        result.archived !== false ||
        result.physically_validated !== false ||
        result.measurement_frame_id !== frame ||
        ![undefined, null, 'left', 'right'].includes(result.face_handedness) ||
        result.triangle_indexes?.join(',') !== key
      )
        throw new Error('Review did not match the selected original sole triangles.');
      setOutcome({ key, result });
    } catch (failure) {
      setOutcome({ key, error: failure instanceof Error ? failure.message : 'Original sole review unavailable.' });
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="club-studio-scale-review" aria-label="Registered mesh sole review">
      <summary className="club-studio-title">Review the club sole for Ground Impact (optional)</summary>
      <p className="club-studio-note">
        Select the complete contact-capable underside on the same registered source mesh, not a visual-only replacement.
      </p>
      {!selectable ? (
        <p>
          This preview is simplified. Open a pickable mesh and register that exact source before reviewing its sole.
        </p>
      ) : (
        <>
          <div className="club-studio-controls">
            <button type="button" disabled={busy} onClick={onPick}>
              Select sole triangles on mesh
            </button>
            <button
              type="button"
              disabled={busy || !key}
              onClick={() => {
                setConfirmed('');
                setOutcome(undefined);
                onClear();
              }}
            >
              Clear selected sole
            </button>
          </div>
          <p>
            Selected original sole triangles: {selected.length}. Measured face frame: {frame}.
          </p>
          <label className="club-studio-label">
            <input
              type="checkbox"
              disabled={!key || busy}
              checked={Boolean(key && confirmed === key)}
              onChange={(event) => {
                setConfirmed(event.currentTarget.checked ? key : '');
                setOutcome(undefined);
              }}
            />
            I confirm this connected region covers the complete contact-capable sole.
          </label>
          <button type="button" disabled={!key || confirmed !== key || busy} onClick={() => void submit()}>
            {busy ? 'Reviewing the original mesh…' : 'Review selected sole without saving'}
          </button>
          {review?.error && <p role="alert">{review.error}</p>}
          {review?.result && onUse && (
            <div className="club-studio-controls">
              <label>
                Named club for Ground replay{' '}
                <select
                  value={target}
                  onChange={(event) => {
                    setTarget(event.currentTarget.value);
                    setUsed('');
                  }}
                >
                  <option value="">Select a saved club</option>
                  {compatible.map((entry) => (
                    <option key={entry.id} value={entry.id}>
                      {entry.club}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                disabled={!target || !compatible.some((entry) => entry.id === target)}
                onClick={() => {
                  const club = readClubBag().profiles.find((entry) => entry.id === target);
                  if (
                    !club ||
                    !club.calibration_json ||
                    !club.live_metric_setup ||
                    !review.result ||
                    !studioSoleMatchesClubAxes(club.live_metric_setup.face_handedness, review.result.face_handedness) ||
                    currentScanCandidate(club, meshSha)?.reviewedInput !== JSON.stringify(registration)
                  )
                    return;
                  onUse({
                    file,
                    result: review.result,
                    evidence: {
                      registration,
                      measurement_frame_id: frame,
                      triangle_indexes: selected,
                      sole_patch_confirmed: true,
                    },
                    clubKey: groundSoleClubBinding(club.playerId, club.id, club),
                  });
                  setUsed(club.club);
                }}
              >
                Use reviewed scan sole for Ground replay
              </button>
              {used && <p>Original scan selected for {used} for this app session.</p>}
            </div>
          )}
          {review?.result && sameRegistration.length > compatible.length && (
            <p>
              For Ground replay, choose the same measured face axes in the saved club setup and this scan registration.
            </p>
          )}
          {review?.result && (
            <p role="status">
              {review.result.vertex_count} original vertices checked in the measured face frame. No ground result was
              calculated or saved. Not physically validated.
            </p>
          )}
        </>
      )}
    </details>
  );
}
