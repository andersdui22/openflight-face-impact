import { useRef, useState } from 'react';
import type { CameraPreviewView } from '../utils/cameraPreviewView';

type Sequence = {
  status: string;
  sampled_frames: number;
  unique_frames: number;
  repeated_sampled_frames: number;
  repeated_luma_kind?: 'uniform' | 'structured' | null;
  host_window_ms: number | null;
  comparison_scope?: string;
  distinct_luma_sha256?: string[];
  dark_frame_count?: number;
  near_ceiling_frame_count?: number;
  unique_round_contour_frames?: number;
  stationary_round_candidate_size?: {
    observations: number;
    median_radius_px: number;
    min_radius_px: number;
    max_radius_px: number;
    live_rim_minimum_radius_px: number;
    relative_to_minimum: 'below' | 'mixed' | 'at_or_above';
  } | null;
  optical_rim_precheck?:
    | { status: 'no_stable_unique_candidate' | 'size_not_consistently_supported'; tested: 0 }
    | { status: 'tested'; tested: number; supported: number; failure_reasons: { frames: number; message: string }[] }
    | null;
  marker_candidate_counts?: (number | null)[];
  near_ceiling_marker_candidate_counts?: (number | null)[];
  marker_candidate_luma_ceiling?: number;
  marker_local_contrast_median?: number | null;
  face_outline_candidate_frames?: number;
  temporal_noise_proxy?: { median_pair_p90_abs_delta_luma: number; eligible_pairs: number } | null;
  edge_spread_proxy?: { median_transition_px: number; eligible_frames: number } | null;
};

type QualityReview = {
  luma: {
    median: number;
    near_black_fraction: number;
    near_ceiling_fraction: number;
    floor_code_fraction?: number;
    mostly_floor_codes?: boolean;
    uniform_code?: number | null;
  };
  marker_candidates: number;
  round_contour_candidates: number;
  host_delivery_fps: number | null;
  advertised_mode_fps: number | null;
  payload_window: { frames: number; unique: number; repeated: number } | null;
  sequence_suggestions: string[];
  preview_suggestions: { marker_level?: number; ball_edge?: number };
  limitations: string;
  sequence: Sequence;
};

function percent(ratio: number) {
  return `${(ratio * 100).toFixed(1)}%`;
}

function metric(value: number | null | undefined, unit: string) {
  return typeof value === 'number' && Number.isFinite(value) ? `${value.toFixed(1)} ${unit}` : 'Not enough evidence';
}

function basis(value: CameraPreviewView) {
  return [value.markerLevel, value.ballEdge, value.faceEdge].join('/');
}

type PreviewSnapshot = { data: QualityReview; basis: string };

function usableSnapshot(value?: PreviewSnapshot): value is PreviewSnapshot {
  const sequence = value?.data.sequence;
  const digests = sequence?.distinct_luma_sha256;
  return (
    sequence?.status === 'diagnostic' &&
    sequence.unique_frames >= 3 &&
    /^[0-9a-f]{64}$/.test(sequence.comparison_scope ?? '') &&
    Array.isArray(digests) &&
    digests.length === sequence.unique_frames &&
    digests.length <= 12 &&
    new Set(digests).size === digests.length &&
    digests.every((digest) => /^[0-9a-f]{64}$/.test(digest))
  );
}

function comparisonStatus(reference: PreviewSnapshot, current?: PreviewSnapshot) {
  if (!usableSnapshot(current)) return 'Wait for at least three new distinct raw images from a confirmed native mode.';
  if (reference.data.sequence.comparison_scope !== current.data.sequence.comparison_scope)
    return 'Camera or native mode differs. Capture the reference again on this mode.';
  if (reference.basis !== current.basis)
    return 'Preview thresholds differ. Restore the reference thresholds or capture a new reference.';
  if (
    current.data.sequence.distinct_luma_sha256?.some((digest) =>
      reference.data.sequence.distinct_luma_sha256?.includes(digest)
    )
  )
    return 'These reviews share raw luminance images. Wait for a separate buffered sample.';
  return null;
}

function nearCeilingCandidateSummary(signal: Sequence) {
  const { marker_candidate_counts: totals, near_ceiling_marker_candidate_counts: peaks } = signal;
  const level = signal.marker_candidate_luma_ceiling;
  if (
    !Number.isInteger(level) ||
    level === undefined ||
    level < 1 ||
    level > 255 ||
    totals?.length !== signal.unique_frames ||
    peaks?.length !== signal.unique_frames
  )
    return 'Not enough evidence';

  let total = 0;
  let nearCeiling = 0;
  let assessed = 0;
  totals.forEach((count, index) => {
    const near = peaks[index];
    if (
      count === null ||
      near === null ||
      !Number.isInteger(count) ||
      !Number.isInteger(near) ||
      near < 0 ||
      near > count
    )
      return;
    assessed += 1;
    total += count;
    nearCeiling += near;
  });
  return total > 0
    ? `${nearCeiling} / ${total} candidates across ${assessed} images (raw luma ≥ ${level})`
    : 'Not enough evidence';
}

function qualityRows(review: PreviewSnapshot) {
  const signal = review.data.sequence;
  const tested = signal.optical_rim_precheck;
  return [
    String(signal.unique_frames),
    tested?.status === 'tested' ? `${tested.supported} / ${tested.tested}` : 'Not tested',
    metric(signal.stationary_round_candidate_size?.median_radius_px, 'px'),
    metric(signal.marker_local_contrast_median, 'luma levels'),
    nearCeilingCandidateSummary(signal),
    metric(review.data.host_delivery_fps, 'host FPS'),
  ];
}

export function CameraPreviewQualityReview({
  origin,
  value,
  onChange,
}: {
  origin: string;
  value: CameraPreviewView;
  onChange: (value: CameraPreviewView) => void;
}) {
  const [review, setReview] = useState<PreviewSnapshot>();
  const [reference, setReference] = useState<PreviewSnapshot>();
  const [sameScene, setSameScene] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const requested = useRef(false);
  const inFlight = useRef(false);

  async function check() {
    if (inFlight.current) return;
    inFlight.current = true;
    requested.current = true;
    setPending(true);
    setError('');
    setReview(undefined);
    try {
      const params = new URLSearchParams({
        quality: 'sequence',
        marker_level: String(value.markerLevel),
        ball_edge: String(value.ballEdge),
        face_edge: String(value.faceEdge),
      });
      const response = await fetch(`${origin}/api/camera/preview.jpg?${params}`, { cache: 'no-store' });
      if (!response.ok) throw new Error();
      const data = (await response.json()) as QualityReview;
      if (!data.sequence || typeof data.sequence.unique_frames !== 'number') throw new Error();
      setReview({ data, basis: basis(value) });
    } catch {
      setError('Insufficient evidence: wait for live preview frames, then review again.');
    } finally {
      inFlight.current = false;
      setPending(false);
    }
  }

  const data = review?.data;
  const signal = data?.sequence;
  const sizeCheck = signal?.stationary_round_candidate_size;
  const rimCheck = signal?.optical_rim_precheck;
  const markerCeiling = signal?.marker_candidate_luma_ceiling;
  const nearCeilingCounts = signal?.near_ceiling_marker_candidate_counts;
  const nearCeilingAssessable = typeof markerCeiling === 'number' && nearCeilingCounts?.some((count) => count !== null);
  const stale = !!review && review.basis !== basis(value);
  return (
    <details
      aria-label="Image quality recommendations"
      onToggle={(event) => {
        if (event.currentTarget.open && !requested.current) void check();
      }}
    >
      <summary>Multi-frame image quality</summary>
      <p>Review samples the recent preview only. Nothing here changes the driver, exported frames, or tracking.</p>
      <button type="button" disabled={pending} onClick={() => void check()}>
        {pending ? 'Reviewing buffered frames…' : 'Review current image quality'}
      </button>
      {error && <p role="status">{error}</p>}
      {usableSnapshot(review) && !stale && (
        <button
          type="button"
          disabled={pending}
          onClick={() => {
            setReference(review);
            setSameScene(false);
          }}
        >
          Keep as comparison reference
        </button>
      )}
      {reference && (
        <section aria-label="Compare preview samples">
          <h3>Compare preview samples</h3>
          <p>
            Keep this reference, adjust lighting or driver settings, then review again. Match the camera, native mode
            and preview thresholds. This does not read actual sensor exposure.
          </p>
          <button
            type="button"
            onClick={() => {
              setReference(undefined);
              setSameScene(false);
            }}
          >
            Clear comparison reference
          </button>
          <label>
            <input type="checkbox" checked={sameScene} onChange={(event) => setSameScene(event.target.checked)} />
            The same stationary ball and scene stayed in view
          </label>
          {sameScene &&
            (() => {
              const issue = stale
                ? 'Refresh the current review after changing preview thresholds.'
                : comparisonStatus(reference, review);
              if (issue || !review) return <p>{issue}</p>;
              const before = qualityRows(reference),
                after = qualityRows(review);
              return (
                <>
                  <table>
                    <thead>
                      <tr>
                        <th>Observation</th>
                        <th>Reference</th>
                        <th>Current</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[
                        'Distinct images',
                        'Supported optical rims',
                        'Round candidate radius',
                        'Marker contrast',
                        'Near-ceiling marker candidates',
                        'Delivered preview rate',
                      ].map((label, index) => (
                        <tr key={label}>
                          <th scope="row">{label}</th>
                          <td>{before[index]}</td>
                          <td>{after[index]}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p>Diagnostic comparison only; not a measurement of ball identity, exposure, or contact precision.</p>
                </>
              );
            })()}
        </section>
      )}
      {data && signal && (
        <>
          <p role="status">
            {signal.sampled_frames} sampled frames: {signal.unique_frames} distinct luma images and{' '}
            {signal.repeated_sampled_frames} repeats
            {signal.host_window_ms !== null ? ` over ${signal.host_window_ms.toFixed(1)} ms of host arrivals` : ''}.
          </p>
          {signal.unique_frames < 3 && (
            <p>Hold the scene in view and retry. This review needs at least three distinct images.</p>
          )}
          {typeof data.luma.uniform_code === 'number' ? (
            <p role="status">
              Latest raw image is uniform at luminance code {data.luma.uniform_code}. Preview brightness cannot recover
              spatial detail.
            </p>
          ) : data.luma.mostly_floor_codes && typeof data.luma.floor_code_fraction === 'number' ? (
            <p role="status">
              {(data.luma.floor_code_fraction * 100).toFixed(2)}% of raw luminance pixels are at floor codes 0 or 1. IR
              dots may still be visible, but missing scene detail cannot be recovered in preview.
            </p>
          ) : null}
          {signal.repeated_luma_kind === 'uniform' && (
            <p>All sampled luminance images are uniformly identical. This does not establish a frozen camera.</p>
          )}
          {signal.repeated_luma_kind === 'structured' && (
            <p>
              All sampled luminance images repeat the same structured picture. Compare a moving scene before diagnosing
              the camera.
            </p>
          )}
          <dl>
            <dt>Latest luminance</dt>
            <dd>
              Median {data.luma.median}; {percent(data.luma.near_black_fraction)} near black;{' '}
              {percent(data.luma.near_ceiling_fraction)} near the luma ceiling.
            </dd>
            <dt>Visibility across distinct images</dt>
            <dd>
              Dark: {signal.dark_frame_count ?? '—'}, near ceiling: {signal.near_ceiling_frame_count ?? '—'}, single
              round candidate: {signal.unique_round_contour_frames ?? '—'}, face-outline candidate:{' '}
              {signal.face_outline_candidate_frames ?? '—'}.
            </dd>
            <dt>Stationary round candidate size</dt>
            <dd>
              {!sizeCheck ? (
                'Not enough consistent evidence'
              ) : (
                <>
                  Radius {metric(sizeCheck.median_radius_px, 'px')} across {sizeCheck.observations} distinct images
                  (range {metric(sizeCheck.min_radius_px, 'px')} to {metric(sizeCheck.max_radius_px, 'px')}). Optical
                  ball-depth estimation needs at least {sizeCheck.live_rim_minimum_radius_px} px radius in the tracking
                  image.
                  {sizeCheck.relative_to_minimum === 'below' && (
                    <p>
                      If this is the ball, it appears too small for optical depth estimation. Compare a tighter native
                      camera framing before calibrating; enlarging the displayed preview does not help.
                    </p>
                  )}
                  {sizeCheck.relative_to_minimum === 'mixed' && (
                    <p>Size is near the minimum. This preview does not establish usable optical depth.</p>
                  )}
                  {sizeCheck.relative_to_minimum === 'at_or_above' && (
                    <p>Size alone does not confirm ball identity, depth, or calibration.</p>
                  )}
                </>
              )}
            </dd>
            {rimCheck && (
              <>
                <dt>Optical ball rim precheck</dt>
                <dd>
                  {rimCheck.status === 'tested' ? (
                    <>
                      <p>
                        {rimCheck.supported} of {rimCheck.tested} distinct candidate frames supported a rim in the
                        original luminance. This stationary check does not confirm ball identity, a moving rim, or
                        contact.
                      </p>
                      {rimCheck.failure_reasons.length > 0 && (
                        <ul>
                          {rimCheck.failure_reasons.map((row) => (
                            <li key={row.message}>
                              {row.frames} {row.frames === 1 ? 'frame' : 'frames'}: {row.message}
                            </li>
                          ))}
                        </ul>
                      )}
                    </>
                  ) : rimCheck.status === 'size_not_consistently_supported' ? (
                    'Not tested: the stationary candidate was not consistently large enough in the tracking image.'
                  ) : (
                    'Not tested: no unique, stable round candidate across distinct preview frames.'
                  )}
                </dd>
              </>
            )}
            <dt>Reflective marker candidates</dt>
            <dd>
              {signal.marker_candidate_counts?.map((count) => count ?? 'unavailable').join(', ') ||
                'Not enough evidence'}
              ; median local contrast: {metric(signal.marker_local_contrast_median, 'luma levels')}.
              {nearCeilingAssessable && (
                <p>
                  Near-ceiling candidates per distinct image:{' '}
                  {nearCeilingCounts?.map((count) => count ?? 'unavailable').join(', ')}. Candidate peak raw luma ≥{' '}
                  {markerCeiling}. This is a review threshold, not the camera driver's clipping limit. These are not
                  confirmed markers.
                </p>
              )}
            </dd>
            <dt>Noise and edge spread proxies, not exposure measurements</dt>
            <dd>
              Temporal noise: {metric(signal.temporal_noise_proxy?.median_pair_p90_abs_delta_luma, 'luma levels')}; edge
              spread: {metric(signal.edge_spread_proxy?.median_transition_px, 'px')}.
            </dd>
          </dl>
          {data.host_delivery_fps !== null && (
            <p>
              Host delivery {data.host_delivery_fps.toFixed(1)} FPS
              {data.advertised_mode_fps !== null ? `; advertised mode ${data.advertised_mode_fps.toFixed(1)} FPS` : ''}.
            </p>
          )}
          {data.payload_window && (
            <p>
              In {data.payload_window.frames} recent hashed frames: {data.payload_window.unique} unique,{' '}
              {data.payload_window.repeated} repeated payloads.
            </p>
          )}
          {data.sequence_suggestions.length > 0 && (
            <ul>
              {data.sequence_suggestions.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          )}
          {stale && <p>Preview settings changed. Refresh the review before applying any suggestion.</p>}
          {data.preview_suggestions.marker_level !== undefined && (
            <button
              type="button"
              disabled={stale || signal.unique_frames < 3}
              onClick={() => {
                const markerLevel = data.preview_suggestions.marker_level;
                if (markerLevel !== undefined) onChange({ ...value, view: 'marker', markerLevel });
              }}
            >
              Try marker level {data.preview_suggestions.marker_level} in preview only
            </button>
          )}
          {data.preview_suggestions.ball_edge !== undefined && (
            <button
              type="button"
              disabled={stale || signal.unique_frames < 3}
              onClick={() => {
                const ballEdge = data.preview_suggestions.ball_edge;
                if (ballEdge !== undefined) onChange({ ...value, view: 'ball', ballEdge });
              }}
            >
              Try ball edge level {data.preview_suggestions.ball_edge} in preview only
            </button>
          )}
          <small>{data.limitations}</small>
        </>
      )}
    </details>
  );
}
