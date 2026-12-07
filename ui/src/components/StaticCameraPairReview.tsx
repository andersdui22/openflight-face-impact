import { useEffect, useRef, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { OpticsCandidate } from './RealShotCalibration';
import { StaticBallDepthCheck, type StaticBallPacket, type StaticBallResult } from './StaticBallDepthCheck';
import './StaticCameraPairReview.css';

import {
  bindStaticOptics,
  readStaticCameraDraft,
  writeStaticCameraDraft,
  type StaticFrameSelection as Selection,
  type StaticPairGroups,
} from '../utils/staticCameraReviewDraft';

type Pixel = [number, number];
type View = {
  index: number;
  frame_sha256: string;
  image_size: Pixel;
  board_choices: { origin_px: Pixel; positive_x_corner_px: Pixel; positive_y_corner_px: Pixel }[];
};
type FitSensitivity = {
  status: 'assessed' | 'unresolved_subset' | 'needs_four_to_six_fit_pairs';
  attempted: number;
  supported: number;
  unresolved_pair_ids: string[];
  max_secondary_center_delta_mm: number | null;
  max_relative_rotation_delta_deg: number | null;
};

type HoldoutSensitivity = {
  checked_subsets: number;
  passing_subsets: number;
  failing_omission_ids: string[];
};

type Fit = {
  held_out: { primary_rms_px: number; secondary_rms_px: number }[];
  fit_sensitivity?: FitSensitivity;
  holdout_sensitivity?: HoldoutSensitivity;
  physically_validated: false;
  exposure_sync_verified: false;
  eligible_for_live_impact: false;
};

function compatibleHoldoutSensitivity(item: HoldoutSensitivity | undefined, fit: FitSensitivity | undefined) {
  if (item === undefined) return true;
  return (
    !!item &&
    !!fit &&
    item.checked_subsets === fit.supported &&
    Number.isInteger(item.passing_subsets) &&
    item.passing_subsets >= 0 &&
    item.passing_subsets <= item.checked_subsets &&
    Array.isArray(item.failing_omission_ids) &&
    item.failing_omission_ids.length === item.checked_subsets - item.passing_subsets &&
    new Set(item.failing_omission_ids).size === item.failing_omission_ids.length &&
    item.failing_omission_ids.every((id) => typeof id === 'string' && !fit.unresolved_pair_ids.includes(id))
  );
}

const errorText = (failure: unknown) =>
  failure instanceof Error ? failure.message : 'The saved checkerboard could not be reviewed.';

function BoardView({
  label,
  optics,
  disabled,
  used,
  onChoice,
}: {
  label: string;
  optics: OpticsCandidate;
  disabled: boolean;
  used: readonly Selection[];
  onChoice: (selection: Selection | null) => void;
}) {
  const [recordingId, setRecordingId] = useState('');
  const [frame, setFrame] = useState('0');
  const [panel, setPanel] = useState<{ image: string; view: View }>();
  const [choice, setChoice] = useState('');
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  useEffect(
    () => () => {
      if (panel) URL.revokeObjectURL(panel.image);
    },
    [panel]
  );
  const [recordings, setRecordings] = useState<string[]>();
  const [catalogueError, setCatalogueError] = useState('');
  const [catalogueRevision, setCatalogueRevision] = useState(0);
  const opticsCandidateJson = JSON.stringify(optics);
  useEffect(() => {
    const request = new AbortController();
    setupRequest('static-camera-board-clips', { optics_candidate_json: opticsCandidateJson }, request.signal)
      .then((response) => response.json())
      .then((result) => {
        if (request.signal.aborted) return;
        if (
          !Array.isArray(result.recordings) ||
          !result.recordings.every(
            (id: unknown) => typeof id === 'string' && /^[a-f0-9]{32}$/.test(id) && id !== optics.recording_id
          )
        )
          throw new Error('The saved checkerboard clip list is unreadable.');
        setRecordings(result.recordings);
      })
      .catch((failure) => {
        if (!request.signal.aborted) setCatalogueError(errorText(failure));
      });
    return () => request.abort();
  }, [opticsCandidateJson, optics.recording_id, catalogueRevision]);
  const ordered = choice === '' ? undefined : panel?.view.board_choices[Number(choice)];
  const canLoad =
    recordings?.includes(recordingId) &&
    frame.trim() !== '' &&
    Number.isSafeInteger(Number(frame)) &&
    Number(frame) >= 0;

  async function load(find = false) {
    if (!recordings?.includes(recordingId) || (!find && !canLoad)) return;
    clear();
    setError('');
    setWorking(true);
    const request = new AbortController();
    pending.current = request;
    try {
      const usedIndexes = used.filter((row) => row.recording_id === recordingId).map((row) => row.index);
      const hint = find
        ? await (
            await setupRequest(
              'static-camera-board-frame',
              {
                id: recordingId,
                optics_candidate_json: JSON.stringify(optics),
                exclude_frame_indexes: [...new Set(usedIndexes)],
              },
              request.signal
            )
          ).json()
        : null;
      if (
        find &&
        (hint?.status !== 'visible_board_hint_requires_review' ||
          hint.recording_id !== recordingId ||
          hint.requires_orientation_confirmation !== true ||
          hint.physically_validated !== false ||
          !Number.isSafeInteger(hint.index) ||
          hint.index < 0 ||
          usedIndexes.includes(hint.index) ||
          typeof hint.frame_sha256 !== 'string' ||
          !/^[a-f0-9]{64}$/.test(hint.frame_sha256))
      )
        throw new Error('The board hint did not match a new original in this recording.');
      const evidence = { id: recordingId, index: hint?.index ?? Number(frame) };
      const [annotation, image] = await Promise.all([
        setupRequest(
          'multiview-board-annotation',
          { ...evidence, optics_candidate_json: JSON.stringify(optics) },
          request.signal
        ).then((response) => response.json() as Promise<View>),
        setupRequest('continuous-frame', { ...evidence, view: 'raw' }, request.signal).then((response) =>
          response.blob()
        ),
      ]);
      if (request.signal.aborted) return;
      if (image.type !== 'image/png' || !image.size) throw new Error('The saved frame is not a readable PNG.');
      if (annotation.index !== evidence.index || (hint && hint.frame_sha256 !== annotation.frame_sha256))
        throw new Error('The visible board did not match the selected original frame.');
      if (hint) setFrame(String(hint.index));
      setPanel({ image: URL.createObjectURL(image), view: annotation });
    } catch (failure) {
      if (!request.signal.aborted) setError(errorText(failure));
    } finally {
      if (!request.signal.aborted) setWorking(false);
    }
  }

  function clear() {
    setChoice('');
    setPanel(undefined);
    onChoice(null);
  }

  return (
    <fieldset disabled={disabled || working} className="static-pair-review__view">
      <legend>{label}</legend>
      <label>
        {label} recording{' '}
        <select
          disabled={!recordings?.length}
          value={recordingId}
          onChange={(event) => {
            setRecordingId(event.target.value);
            clear();
          }}
        >
          <option value="">Select a saved checkerboard clip</option>
          {recordings?.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
        </select>
      </label>
      {catalogueError && <p role="alert">{catalogueError}</p>}
      {!recordings && !catalogueError && <p role="status">Finding compatible saved clips…</p>}
      {recordings?.length === 0 && <p>No separate checkerboard clip matches this camera and mode.</p>}
      {(catalogueError || recordings) && (
        <button
          type="button"
          onClick={() => {
            clear();
            setRecordingId('');
            setRecordings(undefined);
            setCatalogueError('');
            setCatalogueRevision((value) => value + 1);
          }}
        >
          Refresh {label.toLowerCase()} clips
        </button>
      )}
      <label>
        {label} frame{' '}
        <input
          value={frame}
          type="number"
          min={0}
          step={1}
          onChange={(event) => {
            setFrame(event.target.value);
            clear();
          }}
        />
      </label>
      <button type="button" onClick={() => void load(true)} disabled={!recordings?.includes(recordingId)}>
        Find unused {label.toLowerCase()} board frame
      </button>
      <button type="button" onClick={() => void load()} disabled={!canLoad}>
        Read {label.toLowerCase()} board
      </button>
      {error && <p role="alert">{error}</p>}
      {panel && (
        <>
          <label>
            {label} board order{' '}
            <select
              value={choice}
              onChange={(event) => {
                const value = event.target.value;
                setChoice(value);
                onChoice(
                  value === ''
                    ? null
                    : {
                        recording_id: recordingId,
                        index: panel.view.index,
                        frame_sha256: panel.view.frame_sha256,
                        orientation_choice: Number(value),
                      }
                );
              }}
            >
              <option value="">Choose the physically marked order</option>
              {panel.view.board_choices.map((_, index) => (
                <option key={index} value={index}>
                  Order {index + 1}
                </option>
              ))}
            </select>
          </label>
          <svg
            role="img"
            aria-label={`${label} board with origin and axes`}
            viewBox={`0 0 ${panel.view.image_size.join(' ')}`}
            style={{ width: '100%', maxHeight: '19rem' }}
          >
            <image href={panel.image} width={panel.view.image_size[0]} height={panel.view.image_size[1]} />
            {ordered && (
              <>
                <line
                  x1={ordered.origin_px[0]}
                  y1={ordered.origin_px[1]}
                  x2={ordered.positive_x_corner_px[0]}
                  y2={ordered.positive_x_corner_px[1]}
                  stroke="#ff7535"
                  strokeWidth={4}
                  vectorEffect="non-scaling-stroke"
                />
                <line
                  x1={ordered.origin_px[0]}
                  y1={ordered.origin_px[1]}
                  x2={ordered.positive_y_corner_px[0]}
                  y2={ordered.positive_y_corner_px[1]}
                  stroke="#56bbff"
                  strokeWidth={4}
                  vectorEffect="non-scaling-stroke"
                />
                <circle cx={ordered.origin_px[0]} cy={ordered.origin_px[1]} r={8} fill="white" stroke="black" />
              </>
            )}
          </svg>
        </>
      )}
    </fieldset>
  );
}

export function StaticCameraPairReview({
  optics,
  recordings,
  disabled,
}: {
  optics: readonly OpticsCandidate[];
  recordings: readonly string[];
  disabled: boolean;
}) {
  const [primaryId, setPrimaryId] = useState('');
  const [secondaryId, setSecondaryId] = useState('');
  const [primary, setPrimary] = useState<Selection | null>(null);
  const [secondary, setSecondary] = useState<Selection | null>(null);
  const [boardConfirmed, setBoardConfirmed] = useState(false);
  const [pitch, setPitch] = useState(false);
  const [captureSquare, setCaptureSquare] = useState('');
  const [reopenedNeedsBoardCheck, setReopenedNeedsBoardCheck] = useState(false);
  const [includeFitSensitivity, setIncludeFitSensitivity] = useState(false);
  const [split, setSplit] = useState<'fit_pairs' | 'held_out_pairs'>('fit_pairs');
  const [groups, setGroups] = useState<StaticPairGroups>({
    fit_pairs: [],
    held_out_pairs: [],
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<Fit>();
  const [draft, setDraft] = useState(readStaticCameraDraft);
  const [draftStatus, setDraftStatus] = useState('');
  const primaryOptics = optics.find((row) => row.candidate_sha256 === primaryId);
  const secondaryOptics = optics.find((row) => row.candidate_sha256 === secondaryId);
  const distinct =
    primaryOptics && secondaryOptics && primaryOptics.camera_identity !== secondaryOptics.camera_identity;
  const allPairs = [...groups.fit_pairs, ...groups.held_out_pairs];
  const repeated =
    primary &&
    secondary &&
    allPairs.some(({ primary: a, secondary: b }) =>
      [a.frame_sha256, b.frame_sha256].some((hash) => hash === primary.frame_sha256 || hash === secondary.frame_sha256)
    );
  const capturePitch = captureSquare.trim() ? Number(captureSquare) : undefined;
  const validPitch = capturePitch === undefined || (capturePitch >= 0.1 && capturePitch <= 250);
  const allowReview =
    distinct &&
    pitch &&
    validPitch &&
    !reopenedNeedsBoardCheck &&
    groups.fit_pairs.length >= 3 &&
    groups.held_out_pairs.length >= 2;

  const enoughForSensitivity = groups.fit_pairs.length >= 4 && groups.fit_pairs.length <= 6;

  function reset() {
    setPrimary(null);
    setSecondary(null);
    setGroups({ fit_pairs: [], held_out_pairs: [] });
    setBoardConfirmed(false);
    setPitch(false);
    setCaptureSquare('');
    setReopenedNeedsBoardCheck(false);
    setIncludeFitSensitivity(false);
    setResult(undefined);
    setError('');
    setDraftStatus('');
  }

  function requestReview(ballPacket?: StaticBallPacket) {
    if (!allowReview || !primaryOptics || !secondaryOptics) throw new Error('Review the static board geometry first.');
    return setupRequest('static-camera-pair-review', {
      id: groups.fit_pairs[0].primary.recording_id,
      secondary_id: groups.fit_pairs[0].secondary.recording_id,
      primary_optics_candidate_json: JSON.stringify(primaryOptics),
      secondary_optics_candidate_json: JSON.stringify(secondaryOptics),
      measured_pitch_confirmed: pitch,
      ...(capturePitch === undefined ? {} : { board_square_size_mm: capturePitch }),
      ...groups,
      ...(ballPacket
        ? { stationary_ball_check: ballPacket }
        : includeFitSensitivity && enoughForSensitivity
          ? { include_fit_sensitivity: true }
          : {}),
    });
  }

  async function reviewBall(packet: StaticBallPacket): Promise<StaticBallResult> {
    const response = await requestReview(packet);
    const result = (await response.json())?.stationary_ball_check;
    if (
      !result ||
      !Number.isFinite(result.max_center_delta_mm) ||
      !Number.isFinite(result.parallax_deg) ||
      result.exposure_sync_verified !== false ||
      result.eligible_for_live_impact !== false ||
      result.physically_validated !== false
    )
      throw new Error('No compatible stationary ball cross-check was returned.');
    return result;
  }

  function compatibleSensitivity(item: FitSensitivity | undefined) {
    if (!includeFitSensitivity || !enoughForSensitivity) return true;
    if (!item || !['assessed', 'unresolved_subset'].includes(item.status)) return false;
    return (
      item.attempted === groups.fit_pairs.length &&
      Number.isInteger(item.supported) &&
      item.supported >= 0 &&
      item.supported <= item.attempted &&
      Array.isArray(item.unresolved_pair_ids) &&
      item.unresolved_pair_ids.length === item.attempted - item.supported &&
      item.unresolved_pair_ids.every((id) => typeof id === 'string') &&
      (item.status === 'assessed') === (item.supported === item.attempted) &&
      [item.max_secondary_center_delta_mm, item.max_relative_rotation_delta_deg].every((value) =>
        item.supported ? typeof value === 'number' && Number.isFinite(value) && value >= 0 : value === null
      )
    );
  }

  async function review() {
    if (!allowReview || !primaryOptics || !secondaryOptics) return;
    setBusy(true);
    setError('');
    setResult(undefined);
    try {
      const response = await requestReview();
      const reviewed = (await response.json()) as Fit;
      if (
        reviewed?.physically_validated !== false ||
        reviewed.exposure_sync_verified !== false ||
        reviewed.eligible_for_live_impact !== false ||
        !compatibleSensitivity(reviewed.fit_sensitivity) ||
        !compatibleHoldoutSensitivity(reviewed.holdout_sensitivity, reviewed.fit_sensitivity) ||
        !Array.isArray(reviewed.held_out) ||
        reviewed.held_out.length !== groups.held_out_pairs.length ||
        !reviewed.held_out.every((row) =>
          [row?.primary_rms_px, row?.secondary_rms_px].every((rms) => Number.isFinite(rms) && rms >= 0)
        )
      )
        throw new Error('No compatible static board review was returned.');
      setResult(reviewed);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  async function saveDraft() {
    if (!result || !primaryOptics || !secondaryOptics) return;
    setBusy(true);
    setError('');
    try {
      const saved = {
        version: 1 as const,
        primary: await bindStaticOptics(primaryOptics),
        secondary: await bindStaticOptics(secondaryOptics),
        groups,
      };
      writeStaticCameraDraft(saved);
      setDraft(saved);
      setDraftStatus('Saved the reviewed frame references on this computer.');
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  async function reopenDraft() {
    if (!draft) return;
    setBusy(true);
    setError('');
    setDraftStatus('');
    try {
      const p = optics.find((candidate) => candidate.candidate_sha256 === draft.primary.candidate);
      const s = optics.find((candidate) => candidate.candidate_sha256 === draft.secondary.candidate);
      if (!p || !s || p.camera_identity === s.camera_identity)
        throw new Error('Load the original two saved optics before resuming the board review.');
      const [a, b] = await Promise.all([bindStaticOptics(p), bindStaticOptics(s)]);
      if (
        a.serialized_sha256 !== draft.primary.serialized_sha256 ||
        b.serialized_sha256 !== draft.secondary.serialized_sha256
      )
        throw new Error('The saved optics no longer match this board review. Start a new static review.');
      reset();
      setPrimaryId(a.candidate);
      setSecondaryId(b.candidate);
      setGroups(draft.groups);
      setReopenedNeedsBoardCheck(true);
      setDraftStatus(
        'References restored. Reconfirm measured pitch and board agreement, then rerun the original-frame review.'
      );
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  const fitWorst = result && Math.max(...result.held_out.flatMap((row) => [row.primary_rms_px, row.secondary_rms_px]));
  const label = (candidate: OpticsCandidate) =>
    `${String(candidate.mode.width)} × ${String(candidate.mode.height)} · ${candidate.recording_id.slice(0, 8)}`;

  return (
    <details aria-label="Static overhead camera review" className="static-pair-review">
      <summary>Review two fixed cameras</summary>
      <p>
        Choose saved or newly fitted optics for both cameras. Keep the board still for each pair and mark the same
        origin and axes.
      </p>
      <p>This review does not open cameras, synchronize exposures, or enable Face Impact measurements.</p>
      {!optics.length && <p>No saved or newly fitted camera optics are available.</p>}
      {draft && (
        <button type="button" disabled={disabled || busy} onClick={() => void reopenDraft()}>
          Resume saved static review
        </button>
      )}
      {draftStatus && <p aria-live="polite">{draftStatus}</p>}
      <fieldset disabled={disabled || busy} style={{ minWidth: 0 }}>
        <legend>Pair review</legend>
        <label>
          Primary optics{' '}
          <select
            value={primaryId}
            onChange={(e) => {
              setPrimaryId(e.target.value);
              reset();
            }}
          >
            <option value="">Select primary optics</option>
            {optics.map((row) => (
              <option key={row.candidate_sha256} value={row.candidate_sha256}>
                {label(row)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Overhead optics{' '}
          <select
            value={secondaryId}
            onChange={(e) => {
              setSecondaryId(e.target.value);
              reset();
            }}
          >
            <option value="">Select overhead optics</option>
            {optics
              .filter((row) => row.camera_identity !== primaryOptics?.camera_identity)
              .map((row) => (
                <option key={row.candidate_sha256} value={row.candidate_sha256}>
                  {label(row)}
                </option>
              ))}
          </select>
        </label>
        {distinct && (
          <>
            <div className="static-pair-review__views" key={`${primaryId}/${secondaryId}`}>
              <BoardView
                label="Primary"
                used={allPairs.map((pair) => pair.primary)}
                optics={primaryOptics}
                disabled={disabled || busy}
                onChoice={(value) => {
                  setPrimary(value);
                  setBoardConfirmed(false);
                }}
              />
              <BoardView
                label="Overhead"
                used={allPairs.map((pair) => pair.secondary)}
                optics={secondaryOptics}
                disabled={disabled || busy}
                onChoice={(value) => {
                  setSecondary(value);
                  setBoardConfirmed(false);
                }}
              />
            </div>
            <p>White = origin, orange = +X, blue = +Y. Compare the marked physical board in each image.</p>
            <label>
              <input
                type="checkbox"
                checked={boardConfirmed}
                disabled={!primary || !secondary}
                onChange={(e) => setBoardConfirmed(e.target.checked)}
              />
              Board stayed still and its labelled corner order matches
            </label>
            <label>
              Pair use{' '}
              <select value={split} onChange={(e) => setSplit(e.target.value as typeof split)}>
                <option value="fit_pairs">Fit</option>
                <option value="held_out_pairs">Independent check</option>
              </select>
            </label>
            <button
              type="button"
              disabled={!primary || !secondary || !boardConfirmed || !!repeated || allPairs.length >= 16}
              onClick={() => {
                if (!primary || !secondary || repeated || !boardConfirmed) return;
                setGroups({
                  ...groups,
                  [split]: [...groups[split], { primary, secondary, same_static_board_and_order_confirmed: true }],
                });
                setResult(undefined);
                setBoardConfirmed(false);
              }}
            >
              Add static pair
            </button>
            {repeated && <p>Choose two unused original frames before adding another pair.</p>}
            <p aria-live="polite">
              {groups.fit_pairs.length} fit pairs · {groups.held_out_pairs.length} independent check pairs
            </p>
            {(['fit_pairs', 'held_out_pairs'] as const).map(
              (group) =>
                groups[group].length > 0 && (
                  <button
                    key={group}
                    type="button"
                    onClick={() => {
                      setGroups({ ...groups, [group]: groups[group].slice(0, -1) });
                      setResult(undefined);
                    }}
                  >
                    Remove last {group === 'fit_pairs' ? 'fit' : 'check'} pair
                  </button>
                )
            )}
            <label>
              Measured square size for this static board (mm, optional){' '}
              <input
                type="number"
                min="0.1"
                max="250"
                step="any"
                value={captureSquare}
                onChange={(e) => {
                  setCaptureSquare(e.target.value);
                  setPitch(false);
                  setResult(undefined);
                  setError('');
                }}
              />
            </label>
            <p>
              Enter the measured size if this board differs from the one used for saved optics. Leave blank to use the
              common saved square size. This does not change either camera's optics.
            </p>
            <label>
              <input
                type="checkbox"
                checked={pitch}
                onChange={(e) => {
                  setPitch(e.target.checked);
                  setResult(undefined);
                }}
              />
              I measured the board pitch at its actual print size or screen zoom
            </label>
            {reopenedNeedsBoardCheck && (
              <button type="button" onClick={() => setReopenedNeedsBoardCheck(false)}>
                Confirm saved board pairs had matching order and stillness
              </button>
            )}
            <label>
              <input
                type="checkbox"
                checked={includeFitSensitivity && enoughForSensitivity}
                disabled={!enoughForSensitivity}
                onChange={(event) => {
                  setIncludeFitSensitivity(event.target.checked);
                  setResult(undefined);
                }}
              />
              Check sensitivity to individual fitting pairs (four to six fitting pairs)
            </label>
            <button type="button" disabled={!allowReview || busy} onClick={() => void review()}>
              {busy ? 'Reviewing paired board views…' : 'Review static camera geometry'}
            </button>
          </>
        )}
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {result && (
        <p role="status">
          Static review only. Worst independent cross-camera RMS: {fitWorst?.toFixed(3)} px. No timing or physical
          precision has been verified.
        </p>
      )}
      {result?.fit_sensitivity && (
        <aside aria-label="Static fitting-view sensitivity">
          <p>
            {result.fit_sensitivity.supported} of {result.fit_sensitivity.attempted} subsets produced a supported static
            fit. This is variation between fits, not physical uncertainty or timing.
          </p>
          {result.fit_sensitivity.supported > 0 && (
            <p>
              Largest change in overhead camera centre:{' '}
              {result.fit_sensitivity.max_secondary_center_delta_mm?.toFixed(2)} mm. Largest rotation change:{' '}
              {result.fit_sensitivity.max_relative_rotation_delta_deg?.toFixed(3)}°.
            </p>
          )}
          {result.fit_sensitivity.unresolved_pair_ids.length > 0 && (
            <p>Unresolved after omission: {result.fit_sensitivity.unresolved_pair_ids.join(', ')}.</p>
          )}
          {result.holdout_sensitivity && (
            <>
              <p>
                {result.holdout_sensitivity.passing_subsets} of {result.holdout_sensitivity.checked_subsets} fitted
                alternatives passed the same independent board checks. The original review is unchanged.
              </p>
              {result.holdout_sensitivity.failing_omission_ids.length > 0 && (
                <p>
                  Independent checks failed when omitting:{' '}
                  {result.holdout_sensitivity.failing_omission_ids
                    .map((id) => id.replace(/^static-pair-([1-9]\d*)$/, 'fit pair $1'))
                    .join(', ')}
                  .
                </p>
              )}
            </>
          )}
        </aside>
      )}
      {result && (
        <button type="button" disabled={disabled || busy} onClick={() => void saveDraft()}>
          {draft ? 'Replace saved static review references' : 'Save static review references'}
        </button>
      )}
      {result && <StaticBallDepthCheck recordings={recordings} disabled={disabled || busy} run={reviewBall} />}
    </details>
  );
}
