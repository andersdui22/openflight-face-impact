import { useEffect, useRef, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { AnnotationSplit, BoardView } from './RealShotBoardAnnotation';

export type IndexedBoard = Omit<BoardView, 'marker_pixels_px'>;
type LocalizationBasis = 'original_luma_subpixel_candidate' | 'component_weighted_centroid';
type Match = { marker_id: string; pixel_xy: [number, number]; localizationBasis?: LocalizationBasis };
export type InitialMarkerReview = {
  anchor: BoardView;
  targets: IndexedBoard[];
  matches: Record<string, Match[]>;
  abstentions: [string, string][];
};

type Reply = {
  anchor_index: number;
  anchor_frame_sha256: string;
  evidence_class: 'bootstrap_fit_suggestion_requires_review';
  independent_held_out_required: true;
  physically_validated: false;
  target_frames: (Pick<IndexedBoard, 'index' | 'frame_sha256'> & {
    candidate_pixels_px: Match['pixel_xy'][];
    localization_basis?: LocalizationBasis[];
  })[];
  suggested_observations: (Match & { candidate_index: number; view_id: string })[];
  abstentions: [string, string][];
};

function bindReview(anchor: BoardView, targets: IndexedBoard[], result: Reply): InitialMarkerReview {
  if (
    result.evidence_class !== 'bootstrap_fit_suggestion_requires_review' ||
    result.physically_validated !== false ||
    result.independent_held_out_required !== true ||
    result.anchor_index !== anchor.index ||
    result.anchor_frame_sha256 !== anchor.frame_sha256 ||
    result.target_frames.length !== targets.length
  ) {
    throw new Error('The suggestions did not match the selected recording views.');
  }
  const matches: InitialMarkerReview['matches'] = {};
  for (const target of targets) {
    const frame = result.target_frames.find(
      ({ index, frame_sha256 }) => index === target.index && frame_sha256 === target.frame_sha256
    );
    if (!frame) throw new Error('A suggested frame did not match its selected recording payload.');
    if (
      frame.localization_basis !== undefined &&
      (!Array.isArray(frame.localization_basis) ||
        frame.localization_basis.length !== frame.candidate_pixels_px.length ||
        frame.localization_basis.some(
          (basis) => basis !== 'original_luma_subpixel_candidate' && basis !== 'component_weighted_centroid'
        ))
    )
      throw new Error('Marker localization evidence did not match the detected pixels.');
    matches[target.frame_sha256] = [];
    for (const observation of result.suggested_observations.filter(({ view_id }) => view_id === String(frame.index))) {
      const candidate = frame.candidate_pixels_px[observation.candidate_index];
      const { marker_id, pixel_xy } = observation;
      if (
        !Object.hasOwn(anchor.marker_pixels_px, marker_id) ||
        !candidate ||
        candidate[0] !== pixel_xy[0] ||
        candidate[1] !== pixel_xy[1]
      ) {
        throw new Error('A suggestion was not a detected pixel for the anchor labels.');
      }
      matches[target.frame_sha256].push({
        marker_id,
        pixel_xy,
        localizationBasis: frame.localization_basis?.[observation.candidate_index],
      });
    }
  }
  return { anchor, targets, matches, abstentions: result.abstentions };
}

export function RealShotInitialMarkerReview({
  recordingId,
  optics,
  annotations,
  board,
  enabled,
  plannedFitFrames,
  disabled,
  assistedHashes,
  onReview,
}: {
  recordingId: string;
  optics: File | null;
  annotations: AnnotationSplit;
  board: IndexedBoard | null;
  enabled: boolean;
  plannedFitFrames?: readonly Pick<IndexedBoard, 'index' | 'frame_sha256'>[];
  assistedHashes: ReadonlySet<string>;
  disabled: boolean;
  onReview: (review: InitialMarkerReview | null) => void;
}) {
  const [targets, setTargets] = useState<IndexedBoard[]>([]);
  const [anchorHash, setAnchorHash] = useState('');
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const [prepared, setPrepared] = useState(false);
  const activeRequest = useRef<AbortController | null>(null);
  useEffect(() => () => activeRequest.current?.abort(), []);
  const sameOriginal = (left: Pick<IndexedBoard, 'index' | 'frame_sha256'>, right: typeof left) =>
    left.index === right.index && left.frame_sha256 === right.frame_sha256;
  const insideFitPlan = (view: IndexedBoard) =>
    !plannedFitFrames || plannedFitFrames.slice(1).some((receipt) => sameOriginal(view, receipt));
  const anchors = annotations.fit_views.filter(
    (view) =>
      (!plannedFitFrames || (!!plannedFitFrames[0] && sameOriginal(view, plannedFitFrames[0]))) &&
      !assistedHashes.has(view.frame_sha256) &&
      [4, 5].includes(Object.keys(view.marker_pixels_px).length)
  );
  const anchor = anchors.find(({ frame_sha256 }) => frame_sha256 === anchorHash);
  const used = [...annotations.fit_views, ...annotations.validation_views];
  const overlaps = (target: IndexedBoard) =>
    used.some((view) => view.frame_sha256 === target.frame_sha256 || view.index === target.index);
  const spoiled = targets.some((view) => overlaps(view) || !insideFitPlan(view));
  const ready = enabled && !disabled && !working && optics && anchor && targets.length >= 2 && !spoiled;
  const canQueue =
    enabled &&
    !disabled &&
    !working &&
    board &&
    insideFitPlan(board) &&
    targets.length < 8 &&
    !targets.some((view) => view.frame_sha256 === board.frame_sha256 || view.index === board.index) &&
    !overlaps(board);

  function change() {
    activeRequest.current?.abort();
    setError('');
    setPrepared(false);
    onReview(null);
  }

  async function prepare() {
    if (!ready || !anchor || !optics) return;
    change();
    const controller = new AbortController();
    activeRequest.current = controller;
    setWorking(true);
    try {
      const request = {
        id: recordingId,
        optics_candidate_json: await optics.text(),
        rigid_board_attachment_confirmed: true,
        anchor,
        target_fit_views: targets,
      };
      if (new Blob([JSON.stringify(request)]).size > 120 * 1024) {
        throw new Error('Too many annotation bytes. Use fewer fit frames.');
      }
      const response = await setupRequest('multiview-marker-bootstrap', request, controller.signal);
      const result = bindReview(anchor, targets, (await response.json()) as Reply);
      if (controller.signal.aborted) return;
      onReview(result);
      setPrepared(true);
    } catch (failure) {
      if (!controller.signal.aborted)
        setError(failure instanceof Error ? failure.message : 'Initial marker review failed.');
    } finally {
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        if (!controller.signal.aborted) setWorking(false);
      }
    }
  }

  return (
    <details aria-label="Suggest markers before the first fit">
      <summary>Suggest markers before the first fit</summary>
      <p>
        Confirm the rigid attachment above. Add one fully hand-labelled fitting frame as an anchor. Queue two to eight
        other fitting views with confirmed board axes. Keep separate, unassisted images for validation.
      </p>
      <div className="impact-controls__fields">
        <label>
          First-fit anchor
          <select
            value={anchorHash}
            disabled={disabled || working}
            onChange={(event) => {
              change();
              setAnchorHash(event.target.value);
            }}
          >
            <option value="">Choose a fully labelled fit frame</option>
            {anchors.map((view) => (
              <option key={view.frame_sha256} value={view.frame_sha256}>
                Frame {view.index}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          disabled={!canQueue}
          onClick={() => {
            if (!board) return;
            change();
            setTargets((current) => [...current, board]);
          }}
        >
          Queue current frame for fit suggestions
        </button>
        <button type="button" disabled={!ready} onClick={() => void prepare()}>
          {working ? 'Finding marker suggestions…' : 'Find first-fit suggestions'}
        </button>
      </div>
      {plannedFitFrames && (
        <p>
          In the guide, start with the first fully hand-labelled fit frame. Only the other planned fitting originals can
          be queued.
        </p>
      )}
      {spoiled && <p>Remove queued views that are already annotated or are outside the current fit plan.</p>}
      {error && <p role="alert">{error}</p>}
      {prepared && (
        <p>
          Review the queued frames on the replay timeline. Confirm their original board axes and click verified dots
          yourself.
        </p>
      )}
      <ul aria-label="First-fit target frames">
        {targets.map((view) => (
          <li key={view.frame_sha256}>
            Frame {view.index}{' '}
            <button
              type="button"
              disabled={disabled || working}
              onClick={() => {
                change();
                setTargets((current) => current.filter((item) => item !== view));
              }}
            >
              Remove queued frame {view.index}
            </button>
          </li>
        ))}
      </ul>
    </details>
  );
}
