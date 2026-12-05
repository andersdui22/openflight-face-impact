import { useEffect, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { ClubMarkerProfile } from './RealShotClubProfiles';

export type MarkerGeometrySidecar = {
  schema: 'openflight-club-marker-geometry-review-v1';
  player_id: string;
  club_id: string;
  marker_count: number;
  evidence_class: 'detached_candidate_review_only';
  tracking_geometry_ready: false;
  metric_impact_ready: false;
  physically_validated: false;
  markers_by_reference_index: { marker_id: string; held_out_view_count: number; held_out_max_error_px: number }[];
};

type Candidate = { raw: string; ids: string[] };
const reviewAction = 'club-marker-geometry-review';

function readCandidate(raw: string): Candidate {
  const candidate = JSON.parse(raw);
  const ids: unknown = candidate?.geometry?.marker_ids;
  if (
    candidate?.schema !== 'openflight-real-shot-multiview-marker-candidate-v1' ||
    !Array.isArray(ids) ||
    ![4, 5].includes(ids.length) ||
    new Set(ids).size !== ids.length ||
    !ids.every((id) => typeof id === 'string' && id.trim() && id.length <= 128)
  )
    throw new Error('Choose a saved multi-view marker geometry candidate with four or five distinct labels.');
  return { raw, ids };
}

function isReviewOnly(sidecar: MarkerGeometrySidecar | undefined, playerId: string, clubId: string) {
  return (
    sidecar?.schema === 'openflight-club-marker-geometry-review-v1' &&
    sidecar.player_id === playerId &&
    sidecar.club_id === clubId &&
    sidecar.evidence_class === 'detached_candidate_review_only' &&
    sidecar.tracking_geometry_ready === false &&
    sidecar.metric_impact_ready === false &&
    sidecar.physically_validated === false &&
    Array.isArray(sidecar.markers_by_reference_index)
  );
}

export function RealShotMarkerGeometryReview({
  playerId,
  clubId,
  profile,
  stored,
  sessionCandidate,
  disabled,
  onSave,
}: {
  playerId: string;
  clubId: string;
  profile: ClubMarkerProfile;
  stored?: MarkerGeometrySidecar;
  sessionCandidate?: string | null;
  disabled: boolean;
  onSave: (sidecar: MarkerGeometrySidecar | undefined) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [candidate, setCandidate] = useState<Candidate | null>(null);
  const [labels, setLabels] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [checked, setChecked] = useState<{ scope: string; state: 'matches' | 'stale' | 'unavailable' }>();
  const scope = JSON.stringify({ player_id: playerId, club_id: clubId, profile, sidecar: stored });

  useEffect(() => {
    if (!expanded || !stored) return;
    const request = new AbortController();
    setupRequest(reviewAction + '-status', JSON.parse(scope), request.signal)
      .then((response) => response.json())
      .then((result) => {
        if (!request.signal.aborted)
          setChecked({ scope, state: result.matches_profile === true ? 'matches' : 'stale' });
      })
      .catch(() => {
        if (!request.signal.aborted) setChecked({ scope, state: 'unavailable' });
      });
    return () => request.abort();
  }, [expanded, scope, stored]);

  function chooseCandidate(raw: string) {
    const parsed = readCandidate(raw);
    if (parsed.ids.length !== profile.reference_px.length)
      throw new Error('Marker count must match the saved profile.');
    setCandidate(parsed);
    setLabels(parsed.ids.map(() => ''));
    setConfirmed(false);
    setError('');
  }

  const ready =
    !disabled &&
    !busy &&
    !!profile.calibration_json &&
    candidate &&
    confirmed &&
    labels.every(Boolean) &&
    new Set(labels).size === labels.length;

  async function save() {
    if (!ready || !candidate) return;
    setBusy(true);
    setError('');
    try {
      const response = await setupRequest(reviewAction, {
        player_id: playerId,
        club_id: clubId,
        profile,
        candidate_json: candidate.raw,
        marker_ids_by_reference_index: labels,
      });
      const { sidecar } = (await response.json()) as { sidecar?: MarkerGeometrySidecar };
      if (
        !sidecar ||
        !isReviewOnly(sidecar, playerId, clubId) ||
        sidecar.marker_count !== profile.reference_px.length
      ) {
        throw new Error('The returned candidate is not a review-only attachment for this club.');
      }
      onSave(sidecar);
      setCandidate(null);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not save the marker review.');
    } finally {
      setBusy(false);
    }
  }

  const status = checked?.scope === scope ? checked.state : 'checking';
  return (
    <details aria-label="Club marker geometry review" onToggle={(event) => setExpanded(event.currentTarget.open)}>
      <summary>Club marker geometry review (optional)</summary>
      <p>
        Save a board-local candidate for review only. The existing calibration, tracking and impact calculation are
        unchanged.
      </p>
      {stored && (
        <>
          <p role="status">
            {status === 'matches'
              ? 'Saved candidate matches the current profile; not a physical calibration.'
              : status === 'stale'
                ? 'Saved candidate is stale for this profile. Check the reference and optics before replacing it.'
                : status === 'unavailable'
                  ? 'Saved candidate compatibility could not be checked.'
                  : 'Checking the saved candidate…'}
          </p>
          {status === 'matches' && isReviewOnly(stored, playerId, clubId) && (
            <ul aria-label="Saved reference marker assignments">
              {stored.markers_by_reference_index.map((marker, index) => (
                <li key={marker.marker_id}>
                  Reference dot {index + 1}: {marker.marker_id} · {marker.held_out_view_count} declared held-out views
                </li>
              ))}
            </ul>
          )}
          <button
            type="button"
            disabled={disabled || busy}
            onClick={() => {
              try {
                onSave(undefined);
                setError('');
              } catch (failure) {
                setError(failure instanceof Error ? failure.message : 'Could not remove the marker review.');
              }
            }}
          >
            Remove saved marker review
          </button>
        </>
      )}
      {!profile.calibration_json && (
        <p>Save the matching optics candidate on this club before attaching a marker review.</p>
      )}
      {sessionCandidate && (
        <button
          type="button"
          disabled={disabled || busy || !profile.calibration_json}
          onClick={() => {
            try {
              chooseCandidate(sessionCandidate);
            } catch (failure) {
              setCandidate(null);
              setError(failure instanceof Error ? failure.message : 'Could not read the session candidate.');
            }
          }}
        >
          Use marker geometry fitted in this session
        </button>
      )}
      <label>
        Multi-view marker geometry candidate
        <input
          type="file"
          accept=".json,application/json"
          disabled={disabled || busy || !profile.calibration_json}
          onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = '';
            if (!file) return;
            setBusy(true);
            setCandidate(null);
            void (async () => {
              try {
                if (file.size > 64 * 1024) throw new Error('Choose a marker geometry candidate up to 64 KiB.');
                chooseCandidate(await file.text());
              } catch (failure) {
                setError(failure instanceof Error ? failure.message : 'Could not read the candidate.');
              } finally {
                setBusy(false);
              }
            })();
          }}
        />
      </label>
      {candidate && (
        <>
          <p>Match each label to the corresponding dot in the saved reference pixel order. Do not guess.</p>
          <div className="impact-controls__fields">
            {profile.reference_px.map(([x, y], index) => (
              <label key={index}>
                Reference dot {index + 1} ({x}, {y})
                <select
                  value={labels[index] ?? ''}
                  disabled={disabled || busy}
                  onChange={(event) => {
                    setLabels((current) => current.map((id, pos) => (pos === index ? event.target.value : id)));
                    setConfirmed(false);
                  }}
                >
                  <option value="">Choose marker</option>
                  {candidate.ids.map((id) => (
                    <option key={id} value={id}>
                      {id}
                    </option>
                  ))}
                </select>
              </label>
            ))}
            <label>
              <input
                type="checkbox"
                checked={confirmed}
                disabled={disabled || busy}
                onChange={(event) => setConfirmed(event.target.checked)}
              />
              I matched each label to its saved reference dot
            </label>
          </div>
          <button type="button" disabled={!ready} onClick={() => void save()}>
            {busy ? 'Checking candidate…' : 'Save marker review to this club'}
          </button>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
