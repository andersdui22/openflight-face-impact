import { useEffect, useRef, useState } from 'react';
import { RealShotInitialMarkerReview, type InitialMarkerReview } from './RealShotInitialMarkerReview';
import {
  isMarkerLocalizationBasis,
  markerLocalizationHint,
  type LocalizationBasis,
} from '../utils/markerLocalizationBasis';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import { isFittingSample, readFitPointProposals, type FitPoint } from '../utils/recordedFitPointProposals';

type Point = [number, number];
type Orient = {
  board_pixels_px: Point[];
  origin_px: Point;
  positive_x_corner_px: Point;
  positive_y_corner_px: Point;
};
type Detected = {
  index: number;
  frame_sha256: string;
  image_size: Point;
  board_choices: Orient[];
  requires_orientation_confirmation: true;
  matched_board_orientation?: number;
};
export type BoardView = {
  index: number;
  frame_sha256: string;
  board_pixels_px: Point[];
  marker_pixels_px: Record<string, Point>;
};
export type AnnotationSplit = { fit_views: BoardView[]; validation_views: BoardView[] };
type FrameCorrection = { role: keyof AnnotationSplit; view: BoardView };
type PlannedFrame = Pick<BoardView, 'index' | 'frame_sha256'> & { ordered_board_pixels_sha256?: string };
export type FramePlan = Record<keyof AnnotationSplit, PlannedFrame[]> & {
  supplemental_fit_view?: PlannedFrame;
  retained?: Record<keyof AnnotationSplit, number[]>;
  pose_precheck?: {
    board: { columns: number; rows: number; square_size_mm: number };
    rejected_views: { index: number; reason: string; role?: keyof AnnotationSplit }[];
    qualified_frames: number;
    additional_views_needed: number;
  };
  fit_anchor_precheck?: {
    basis: 'unlabelled_component_hint';
    physically_validated: false;
    status: 'no_unique_hint' | 'first_fit_hint';
    index?: number;
    candidate_count?: number;
  };
  board_direction_precheck?: {
    basis: 'unconfirmed_board_center_only';
    status: 'more_sideways_separation_needed' | 'board_direction_separation_seen' | 'unavailable';
    physically_validated: false;
  };
};
const roles = ['fit_views', 'validation_views'] as const;

function validPlan(value: FramePlan) {
  if (!value || !Array.isArray(value.fit_views) || !Array.isArray(value.validation_views)) return false;
  const missing = 5 - value.fit_views.length - value.validation_views.length;
  if (
    value.fit_views.length > 3 ||
    value.validation_views.length > 2 ||
    missing < 0 ||
    missing !== (value.pose_precheck?.additional_views_needed ?? 0)
  )
    return false;
  const frames = [...value.fit_views, ...value.validation_views];
  if (value.supplemental_fit_view !== undefined) frames.push(value.supplemental_fit_view);
  return (
    frames.every(
      (frame) => Number.isSafeInteger(frame?.index) && frame.index >= 0 && /^[a-f0-9]{64}$/.test(frame.frame_sha256)
    ) &&
    new Set(frames.map((frame) => frame.index)).size === frames.length &&
    new Set(frames.map((frame) => frame.frame_sha256)).size === frames.length
  );
}
function unreviewedPlanFrames(plan: FramePlan, annotations: AnnotationSplit) {
  return roles.flatMap((role) =>
    plan[role].filter(
      (frame) =>
        !annotations[role].some((view) => view.index === frame.index && view.frame_sha256 === frame.frame_sha256)
    )
  );
}

type SuggestedMatch = { marker_id: string; pixel_xy: Point; candidate_index?: number };
type Suggestions = {
  frame_sha256: string;
  matches: SuggestedMatch[];
  abstentions: [string, string][];
  physically_validated: false;
  evidence_class: 'suggested_correspondence_requires_review';
  localization_basis?: unknown[];
};

const ids = ['A', 'B', 'C', 'D', 'E'] as const;

export type FaceLandmarkChoice = { id: string; label: string };

export function RealShotBoardAnnotation({
  recordingId,
  frameIndex,
  optics,
  annotations,
  seedMarkerIds,
  rigid,
  assistedHashes,
  onAssisted,
  onChange,
  disabled,
  faceLandmarks,
  annotationHeading,
  advanceOnClick = false,
  guidedNavigation = false,
  guidedStartOpticsJson,
  onGuidedOptics,
  initialPlan = null,
  namedViewReview,
  onPlan,
  allowSupplementalFit = false,
  onPoseError,
  onBeforeRepair,
  clubBoardSquareSizeMm,
}: {
  recordingId: string;
  frameIndex: number;
  optics: File | null;
  annotations: AnnotationSplit;
  seedMarkerIds: string[] | null;
  rigid: boolean;
  assistedHashes: ReadonlySet<string>;
  onAssisted: (hashes: string[]) => void;
  onChange: (views: AnnotationSplit) => void;
  disabled: boolean;
  faceLandmarks?: readonly FaceLandmarkChoice[];
  annotationHeading?: string;
  advanceOnClick?: boolean;
  guidedNavigation?: boolean;
  guidedStartOpticsJson?: string;
  onGuidedOptics?: (file: File) => void;
  initialPlan?: FramePlan | null;
  namedViewReview?: Record<string, unknown>;
  onPlan?: (value: FramePlan) => void;
  allowSupplementalFit?: boolean;
  onPoseError?: (error: string) => void;
  onBeforeRepair?: (annotations: AnnotationSplit) => void;
  clubBoardSquareSizeMm?: number;
}) {
  const faceMode = !!faceLandmarks;
  const choices = faceLandmarks ?? ids.map((id) => ({ id, label: id }));
  const firstMarker = choices[0].id;
  const pointName = faceMode ? 'landmark' : 'marker';
  const heading =
    annotationHeading ?? (faceMode ? 'Mark face landmarks in saved frames' : 'Annotate saved calibration frames');
  const [preview, setPreview] = useState<{ detection: Detected; url: string } | null>(null);
  const [orientation, setOrientation] = useState('');
  const [correction, setCorrection] = useState<FrameCorrection | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [marker, setMarker] = useState(firstMarker);
  const [points, setPoints] = useState<Record<string, Point>>({});
  const [split, setSplit] = useState<keyof AnnotationSplit>('fit_views');
  const [busy, setBusy] = useState(false);
  const [plan, setPlan] = useState<FramePlan | null>(initialPlan);
  const planRequest = useRef<AbortController | null>(null);
  const frameRequest = useRef<AbortController | null>(null);
  useEffect(() => () => frameRequest.current?.abort(), [recordingId, optics, guidedStartOpticsJson]);
  const remainingPlanFrames = guidedNavigation && plan ? unreviewedPlanFrames(plan, annotations) : null;
  const namedPlanScope = JSON.stringify(namedViewReview ?? null);
  const anchorHint = plan?.fit_anchor_precheck;
  useEffect(() => () => planRequest.current?.abort(), [namedPlanScope, optics, guidedStartOpticsJson]);
  const [error, setError] = useState('');
  const [suggestions, setSuggestions] = useState<{ scope: string; result: Suggestions } | null>(null);
  const [initialReview, setInitialReview] = useState<InitialMarkerReview | null>(null);
  const [anchor, setAnchor] = useState('');
  const [threshold, setThreshold] = useState('100');
  const [anchorPixels, setAnchorPixels] = useState<{
    scope: string;
    points: Point[];
    basis?: LocalizationBasis[];
  } | null>(null);
  const [localDotReview, setLocalDotReview] = useState<{ scope: string; centres: Record<string, Point> } | null>(null);
  const localDotScope = JSON.stringify([preview?.detection.frame_sha256, points]);
  const shownCentres = localDotReview?.scope === localDotScope ? localDotReview.centres : null;
  const anchorRequest = useRef<AbortController | null>(null);
  const thresholdValue = Number(threshold);
  const validThreshold = Number.isInteger(thresholdValue) && thresholdValue >= 1 && thresholdValue <= 254;
  const anchors = annotations.fit_views.filter((view) => seedMarkerIds?.every((id) => id in view.marker_pixels_px));
  const supplemental = guidedNavigation && !faceMode ? plan?.supplemental_fit_view : undefined;
  const supplementalAlreadyUsed =
    !!supplemental && annotations.fit_views.some((view) => view.frame_sha256 === supplemental.frame_sha256);
  const plannedRole =
    preview &&
    (supplemental?.frame_sha256 === preview.detection.frame_sha256
      ? 'fit_views'
      : roles.find((role) => plan?.[role].some((frame) => frame.frame_sha256 === preview.detection.frame_sha256)));
  const reservedCheck = plannedRole === 'validation_views';
  const reviewByHand = !!plan || faceMode;
  const assisted = !!preview && assistedHashes.has(preview.detection.frame_sha256);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const choice = orientation !== '' ? preview?.detection.board_choices[Number(orientation)] : undefined;
  const activeBoard =
    preview && choice && confirmed
      ? {
          index: preview.detection.index,
          frame_sha256: preview.detection.frame_sha256,
          board_pixels_px: choice.board_pixels_px,
        }
      : null;
  // Guided fit transfer starts from the first observed fitting frame;
  // model-assisted marker targets never become bootstrap anchors.
  const sourceReceipt = plan?.fit_views[0];
  const anchorDetection =
    !faceMode &&
    guidedNavigation &&
    rigid &&
    confirmed &&
    split === 'fit_views' &&
    !correction &&
    sourceReceipt &&
    preview?.detection.index === sourceReceipt.index &&
    preview.detection.frame_sha256 === sourceReceipt.frame_sha256
      ? preview.detection
      : null;
  const anchorScope = anchorDetection
    ? JSON.stringify([recordingId, anchorDetection.index, anchorDetection.frame_sha256, orientation])
    : '';
  const shownAnchor = anchorPixels?.scope === anchorScope ? anchorPixels : null;
  useEffect(() => () => anchorRequest.current?.abort(), [anchorScope]);
  const sourceView =
    sourceReceipt &&
    annotations.fit_views.find(
      (row) => row.index === sourceReceipt.index && row.frame_sha256 === sourceReceipt.frame_sha256
    );
  const sourcePoints =
    sourceView && Object.fromEntries(Object.entries(sourceView.marker_pixels_px).filter(([id]) => isFittingSample(id)));
  const fitPair =
    faceMode &&
    namedViewReview &&
    confirmed &&
    sourceReceipt &&
    sourcePoints &&
    preview &&
    Object.keys(sourcePoints).length > 0 &&
    plannedRole === 'fit_views' &&
    activeBoard &&
    split === 'fit_views' &&
    sourceReceipt.index !== activeBoard.index
      ? {
          source: { index: sourceReceipt.index, frame_sha256: sourceReceipt.frame_sha256 },
          target: { index: activeBoard.index, frame_sha256: activeBoard.frame_sha256 },
          sourcePoints,
          imageSize: preview.detection.image_size,
          targetBoard: activeBoard.board_pixels_px,
        }
      : null;
  const matchScope = fitPair ? JSON.stringify([recordingId, fitPair, namedPlanScope]) : '';
  const [fitProposals, setFitProposals] = useState<{ scope: string; rows: FitPoint[] } | null>(null);
  const fitRequest = useRef<AbortController | null>(null);
  useEffect(() => () => fitRequest.current?.abort(), [matchScope, optics]);
  const fitRows = fitProposals?.scope === matchScope ? fitProposals.rows : null;
  const availableProposals = fitRows?.filter((row) => row.pixel_xy && !(row.landmark_id in points)) ?? [];

  const guidedMarkerBootstrap = guidedNavigation && !!plan && !faceMode;
  const markerBootstrapEnabled = rigid && !seedMarkerIds && (!reviewByHand || guidedMarkerBootstrap);
  const initialTarget =
    markerBootstrapEnabled &&
    split === 'fit_views' &&
    (!plan || plannedRole === 'fit_views') &&
    activeBoard &&
    initialReview?.targets.find(
      (target) =>
        target.frame_sha256 === activeBoard.frame_sha256 &&
        target.index === activeBoard.index &&
        JSON.stringify(target.board_pixels_px) === JSON.stringify(activeBoard.board_pixels_px)
    );
  const initialOverlay =
    initialTarget && initialReview && rigid && annotations.fit_views.includes(initialReview.anchor)
      ? {
          matches: initialReview.matches[initialTarget.frame_sha256],
          abstentions: Object.keys(initialReview.anchor.marker_pixels_px)
            .filter((id) => !initialReview.matches[initialTarget.frame_sha256].some((item) => item.marker_id === id))
            .map((id) => initialReview.abstentions.find(([label]) => label === id) ?? [id, 'not_matched_in_this_view']),
        }
      : null;
  const suggestionScope =
    activeBoard && JSON.stringify([recordingId, activeBoard, anchor, thresholdValue, annotations]);
  const laterSuggestions = seedMarkerIds && suggestions?.scope === suggestionScope ? suggestions.result : null;
  const visibleSuggestions = laterSuggestions ?? initialOverlay;
  const duplicate =
    preview &&
    [...annotations.fit_views, ...annotations.validation_views].some(
      (row) => row !== correction?.view && row.frame_sha256 === preview.detection.frame_sha256
    );
  useEffect(() => {
    const url = preview?.url;
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [preview]);

  async function suggestPlan(kind: 'current' | 'named' | 'saved' | 'repair' = 'current', replaceIndex?: number) {
    const repair = kind === 'repair';
    const scale = clubBoardSquareSizeMm === undefined ? {} : { club_board_square_size_mm: clubBoardSquareSizeMm };
    if (busy || disabled || !rigid) return;
    if (!repair && (assistedHashes.size || annotations.fit_views.length || annotations.validation_views.length)) return;
    if (kind === 'named' && !namedViewReview) return;
    if (kind === 'saved' && (!guidedStartOpticsJson || !onGuidedOptics || optics || plan)) return;
    const source =
      kind === 'saved' && guidedStartOpticsJson
        ? new File([guidedStartOpticsJson], 'saved-camera-optics.json', { type: 'application/json' })
        : optics;
    if (!source) return;
    const controller = new AbortController();
    planRequest.current = controller;
    setError('');
    setBusy(true);
    try {
      if (source.size > 64 * 1024) throw new Error('Choose an optics candidate up to 64 KiB.');
      const result = await setupRequest(
        'multiview-suggest-views',
        {
          id: recordingId,
          rigid_board_attachment_confirmed: true,
          optics_candidate_json: await source.text(),
          ...scale,
          ...(kind === 'named' && { named_club_review: namedViewReview, include_board_receipts: true }),
          ...(kind !== 'named' && !repair && guidedNavigation && !faceMode && { prefer_visible_marker_anchor: true }),
          ...(repair && { recheck_annotations: annotations, assisted_frame_hashes: [...assistedHashes] }),
          ...(replaceIndex !== undefined && { replace_annotation_index: replaceIndex }),
        },
        controller.signal
      ).then((response) => response.json() as Promise<FramePlan>);
      if (!validPlan(result) || (repair && !result.retained))
        throw new Error('The saved recording did not return a valid set of frame receipts.');
      if (replaceIndex !== undefined) {
        const role = roles.find((key) => annotations[key].some((row) => row.index === replaceIndex));
        if (!role || !result[role].some((row) => !result.retained?.[role].includes(row.index))) {
          throw new Error('No distinct suitable replacement was found. The original marks were kept.');
        }
      }
      if (mounted.current && !controller.signal.aborted) {
        const kept = result.retained
          ? {
              fit_views: annotations.fit_views.filter((row) => result.retained?.fit_views.includes(row.index)),
              validation_views: annotations.validation_views.filter((row) =>
                result.retained?.validation_views.includes(row.index)
              ),
            }
          : annotations;
        if (repair) {
          onBeforeRepair?.(annotations);
          onChange(kept);
        }
        setPreview(null);
        setPlan(result);
        onPlan?.(result);
        const next = unreviewedPlanFrames(result, kept)[0];
        if (guidedNavigation && next) await load(next.index, result, undefined, source);
        if (kind === 'saved' && mounted.current && !controller.signal.aborted) onGuidedOptics?.(source);
      }
    } catch (failure) {
      if (mounted.current && !controller.signal.aborted) {
        const message = failure instanceof Error ? failure.message : 'Frame selection failed.';
        setError(message);
        onPoseError?.(message);
      }
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  async function load(index = frameIndex, reviewedPlan = plan, edit?: FrameCorrection, source = optics) {
    const extra = guidedNavigation && !faceMode ? reviewedPlan?.supplemental_fit_view : undefined;
    if (extra?.index === index && !allowSupplementalFit && !edit) return;
    const planned =
      extra?.index === index
        ? { role: 'fit_views' as const, candidate: extra }
        : reviewedPlan
          ? roles
              .map((role) => ({ role, candidate: reviewedPlan[role].find((item) => item.index === index) }))
              .find((entry) => entry.candidate)
          : undefined;
    if (!source) return;
    frameRequest.current?.abort();
    const controller = new AbortController();
    frameRequest.current = controller;
    setPreview(null);
    setCorrection(null);
    setSuggestions(null);
    setAnchorPixels(null);
    setError('');
    setOrientation('');
    setConfirmed(false);
    setMarker(firstMarker);
    setPoints({});
    setBusy(true);
    try {
      if (source.size > 64 * 1024) throw new Error('Choose an optics candidate up to 64 KiB.');
      const [detection, blob] = await Promise.all([
        setupRequest(
          'multiview-board-annotation',
          {
            id: recordingId,
            index,
            optics_candidate_json: await source.text(),
            ...(clubBoardSquareSizeMm !== undefined && { club_board_square_size_mm: clubBoardSquareSizeMm }),
            ...(planned?.candidate?.ordered_board_pixels_sha256 && {
              ordered_board_pixels_sha256: planned.candidate.ordered_board_pixels_sha256,
            }),
            ...(!faceMode && { require_marker_board_pose: true }),
          },
          controller.signal
        ).then((result) => result.json() as Promise<Detected>),
        setupRequest('continuous-frame', { id: recordingId, index, view: 'raw' }, controller.signal).then((result) =>
          result.blob()
        ),
      ]);
      if (
        detection.index !== index ||
        (planned && planned.candidate?.frame_sha256 !== detection.frame_sha256) ||
        !detection.requires_orientation_confirmation ||
        !detection.board_choices.length
      )
        throw new Error('The board detection did not match the selected frame.');
      const savedOrientation = edit
        ? detection.board_choices.findIndex(
            (entry) =>
              entry.board_pixels_px.length === edit.view.board_pixels_px.length &&
              entry.board_pixels_px.every(
                ([x, y], i) => x === edit.view.board_pixels_px[i][0] && y === edit.view.board_pixels_px[i][1]
              )
          )
        : -1;
      if (edit && (edit.view.frame_sha256 !== detection.frame_sha256 || savedOrientation < 0))
        throw new Error('The saved frame or previously confirmed board axes could not be verified.');
      if (mounted.current && !controller.signal.aborted) {
        setPreview({ detection, url: URL.createObjectURL(blob) });
        if (edit) {
          setCorrection(edit);
          setSplit(edit.role);
          setOrientation(String(savedOrientation));
          setConfirmed(true);
          setPoints(edit.view.marker_pixels_px);
        } else if (planned) {
          setSplit(planned.role);
          const reuse = detection.matched_board_orientation;
          if (
            planned.candidate?.ordered_board_pixels_sha256 &&
            reuse !== undefined &&
            Number.isSafeInteger(reuse) &&
            detection.board_choices[reuse]
          ) {
            setOrientation(String(reuse));
          }
        } else if (assistedHashes.has(detection.frame_sha256)) setSplit('fit_views');
      }
    } catch (failure) {
      if (mounted.current && !controller.signal.aborted) {
        const message = failure instanceof Error ? failure.message : 'Board detection failed.';
        setError(message);
        onPoseError?.(message);
      }
    } finally {
      if (mounted.current && frameRequest.current === controller) setBusy(false);
    }
  }

  async function suggest() {
    if (!optics || !preview || !choice || !confirmed || duplicate || !seedMarkerIds || !validThreshold || reviewByHand)
      return;
    const chosen = anchors.find((view) => view.frame_sha256 === anchor);
    if (!chosen) return;
    const { index, frame_sha256 } = preview.detection;
    setError('');
    setSuggestions(null);
    setBusy(true);
    try {
      const response = await setupRequest('multiview-marker-correspondence', {
        id: recordingId,
        optics_candidate_json: await optics.text(),
        ...(clubBoardSquareSizeMm !== undefined && { club_board_square_size_mm: clubBoardSquareSizeMm }),
        rigid_board_attachment_confirmed: true,
        annotations,
        anchor_index: chosen.index,
        marker_threshold: thresholdValue,
        target: { index, frame_sha256, board_pixels_px: choice.board_pixels_px },
      });
      const result = (await response.json()) as Suggestions;
      if (
        result.frame_sha256 !== frame_sha256 ||
        result.evidence_class !== 'suggested_correspondence_requires_review' ||
        result.physically_validated !== false
      ) {
        throw new Error('The returned suggestions did not match this recorded frame.');
      }
      if (mounted.current && suggestionScope) {
        setSuggestions({ scope: suggestionScope, result });
        onAssisted([frame_sha256]);
        setSplit('fit_views');
      }
    } catch (failure) {
      if (mounted.current) setError(failure instanceof Error ? failure.message : 'Marker suggestions failed.');
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  async function requestAnchorPixels() {
    if (disabled || busy || !anchorDetection) return;
    const controller = new AbortController();
    anchorRequest.current?.abort();
    anchorRequest.current = controller;
    setError('');
    setAnchorPixels(null);
    setBusy(true);
    const { index, frame_sha256, image_size } = anchorDetection;
    try {
      const response = await setupRequest(
        'multiview-marker-anchor-pixels',
        {
          id: recordingId,
          frame: { index, frame_sha256 },
        },
        controller.signal
      );
      const result = await response.json();
      const raw: unknown = result?.unlabelled_pixels_px;
      const basis: unknown = result?.localization_basis;
      if (
        result?.index !== index ||
        result.frame_sha256 !== frame_sha256 ||
        result.evidence_class !== 'visible_candidate_requires_review' ||
        JSON.stringify(result.image_size) !== JSON.stringify(image_size) ||
        !Array.isArray(raw) ||
        raw.length > 12 ||
        (basis !== undefined &&
          (!Array.isArray(basis) || basis.length !== raw.length || !basis.every(isMarkerLocalizationBasis))) ||
        !raw.every(
          (point) =>
            Array.isArray(point) &&
            point.length === 2 &&
            point.every((x, axis) => Number.isFinite(x) && x >= 0 && x < image_size[axis])
        )
      )
        throw new Error('The reflection proposals did not match the selected original frame.');
      if (mounted.current && !controller.signal.aborted) {
        setAnchorPixels({
          scope: anchorScope,
          points: raw as Point[],
          basis: basis as LocalizationBasis[] | undefined,
        });
        if (raw.length) onAssisted([frame_sha256]);
      }
    } catch (failure) {
      if (mounted.current && !controller.signal.aborted)
        setError(failure instanceof Error ? failure.message : 'Reflection candidates could not be found.');
    } finally {
      if (mounted.current && anchorRequest.current === controller) setBusy(false);
    }
  }

  async function requestLocalDotCentres() {
    if (!preview || !confirmed || faceMode || !Object.keys(points).length || busy || disabled) return;
    const { index, frame_sha256, image_size } = preview.detection;
    setBusy(true);
    setError('');
    setLocalDotReview(null);
    try {
      const response = await setupRequest('multiview-local-dot-centres', {
        id: recordingId,
        frame: { index, frame_sha256 },
        marker_pixels_px: points,
      });
      const result = await response.json();
      const centres = result?.suggested_centres_px as Record<string, Point> | undefined;
      if (
        result?.index !== index ||
        result.frame_sha256 !== frame_sha256 ||
        result.evidence_class !== 'local_original_luma_requires_review' ||
        !centres ||
        !Object.entries(centres).every(
          ([id, point]) =>
            Object.hasOwn(points, id) &&
            Array.isArray(point) &&
            point.length === 2 &&
            point.every((x, axis) => Number.isFinite(x) && x >= 0 && x < image_size[axis])
        )
      )
        throw new Error('Dot centres did not match this original frame.');
      if (mounted.current) setLocalDotReview({ scope: localDotScope, centres });
    } catch (failure) {
      if (mounted.current) setError(failure instanceof Error ? failure.message : 'Dot centres could not be reviewed.');
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  async function requestFitProposals() {
    if (disabled || busy || !optics || !fitPair || !namedViewReview) return;
    const controller = new AbortController();
    fitRequest.current = controller;
    setError('');
    setFitProposals(null);
    setBusy(true);
    try {
      const response = await setupRequest(
        'multiview-face-fit-proposal',
        {
          id: recordingId,
          optics_candidate_json: await optics.text(),
          named_club_review: namedViewReview,
          ...(clubBoardSquareSizeMm !== undefined && { club_board_square_size_mm: clubBoardSquareSizeMm }),
          rigid_board_attachment_confirmed: true,
          confirmed_source_observation: true,
          source: fitPair.source,
          target: fitPair.target,
          observed_points: fitPair.sourcePoints,
        },
        controller.signal
      );
      const rows = readFitPointProposals(await response.json(), {
        recordingId,
        source: fitPair.source,
        target: fitPair.target,
        roles: Object.keys(fitPair.sourcePoints),
        imageSize: fitPair.imageSize,
      });
      if (mounted.current && !controller.signal.aborted) setFitProposals({ scope: matchScope, rows });
    } catch (failure) {
      if (mounted.current && !controller.signal.aborted)
        setError(failure instanceof Error ? failure.message : 'Fit point suggestions failed.');
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  function add() {
    if (
      disabled ||
      busy ||
      !preview ||
      !choice ||
      !confirmed ||
      duplicate ||
      (assisted && split === 'validation_views') ||
      (plannedRole && plannedRole !== split) ||
      !Object.keys(points).length ||
      (correction ? !annotations[split].includes(correction.view) : annotations[split].length >= 24)
    )
      return;
    const nextView = {
      index: preview.detection.index,
      frame_sha256: preview.detection.frame_sha256,
      board_pixels_px: choice.board_pixels_px,
      marker_pixels_px: points,
    };
    const updated = {
      ...annotations,
      [split]: correction
        ? annotations[split].map((row) => (row === correction.view ? nextView : row))
        : [...annotations[split], nextView],
    };
    onChange(updated);
    setPreview(null);
    setCorrection(null);
    if (guidedNavigation && plan && plannedRole) {
      const next = unreviewedPlanFrames(plan, updated)[0];
      if (next) void load(next.index, plan);
    }
  }

  return (
    <details aria-label={heading}>
      <summary>{heading}</summary>
      <p>
        {guidedNavigation
          ? 'Start with the suggested views. The guide opens the next view after you add your observations. '
          : 'Use the replay timeline to select a frame, then load it here. '}
        Confirm the same physical board origin and positive axes in every view.{' '}
        {annotationHeading
          ? 'Click the confirmed point for the selected role. Leave hidden or uncertain points unmarked.'
          : faceMode
            ? 'Click only a face landmark you can identify in the original image. Leave it unmarked if uncertain.'
            : 'Click only dots you can see, and keep each letter assigned to the same physical dot.'}
      </p>
      {guidedNavigation && guidedStartOpticsJson && onGuidedOptics && !optics && (
        <div role="group" aria-label="Start guide with saved optics">
          <p>Matching optics are available for this recording. They will be used in this review only.</p>
          <button
            type="button"
            disabled={
              disabled ||
              busy ||
              !rigid ||
              !!plan ||
              !!assistedHashes.size ||
              !!annotations.fit_views.length ||
              !!annotations.validation_views.length
            }
            onClick={() => void suggestPlan('saved')}
          >
            Use matching saved optics and suggest views
          </button>
        </div>
      )}
      <button
        type="button"
        disabled={
          disabled ||
          busy ||
          !optics ||
          !rigid ||
          !!plan ||
          assistedHashes.size > 0 ||
          annotations.fit_views.length > 0 ||
          annotations.validation_views.length > 0
        }
        onClick={() => void suggestPlan()}
      >
        Suggest three fitting and two independent check frames
      </button>
      {namedViewReview && (
        <button
          type="button"
          disabled={
            disabled ||
            busy ||
            !optics ||
            !rigid ||
            assistedHashes.size > 0 ||
            annotations.fit_views.length > 0 ||
            annotations.validation_views.length > 0
          }
          onClick={() => void suggestPlan('named')}
        >
          Use saved club review frames
        </button>
      )}
      {!faceMode && (annotations.fit_views.length > 0 || annotations.validation_views.length > 0) && (
        <button
          type="button"
          disabled={disabled || busy || !optics || !rigid}
          onClick={() => void suggestPlan('repair')}
        >
          Recheck poses and replace unsuitable frames
        </button>
      )}
      {plan && (
        <fieldset aria-label="Guided calibration frames" disabled={disabled || busy}>
          <legend>Guided calibration frames</legend>
          {plan.pose_precheck && (
            <>
              <p>
                Board for this run: {plan.pose_precheck.board.columns} × {plan.pose_precheck.board.rows} inner corners,{' '}
                {clubBoardSquareSizeMm ?? plan.pose_precheck.board.square_size_mm} mm per square. Check this against the
                physical board. The camera cannot verify its scale from an image alone.
              </p>
              {plan.pose_precheck.additional_views_needed > 0 && (
                <p role="alert">
                  Need {plan.pose_precheck.additional_views_needed} more independent, unambiguous board views. Keep the
                  board rigidly attached and move the assembly closer and sideways, with the whole board visible.
                </p>
              )}
              {plan.pose_precheck.rejected_views.length > 0 && (
                <details>
                  <summary>Board pose exclusions ({plan.pose_precheck.rejected_views.length})</summary>
                  <ul>
                    {plan.pose_precheck.rejected_views.map(({ index, reason, role }) => (
                      <li key={index}>
                        {role === 'validation_views' ? 'Check: ' : role === 'fit_views' ? 'Fit: ' : ''}
                        {reason}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </>
          )}
          {remainingPlanFrames && !plan.pose_precheck?.additional_views_needed && (
            <p role="status">
              {remainingPlanFrames.length
                ? `${5 - remainingPlanFrames.length} of 5 views reviewed`
                : 'All five views reviewed. Run the separate fit and check.'}
            </p>
          )}
          <p>
            {faceMode
              ? 'These are board views, not confirmed face landmarks. Review the board axes and visible landmarks in each.'
              : 'These are board views, not confirmed dot observations. Review the board axes and dots in each.'}
          </p>
          {!faceMode &&
            anchorHint?.basis === 'unlabelled_component_hint' &&
            anchorHint.status === 'first_fit_hint' &&
            anchorHint.physically_validated === false &&
            anchorHint.index === plan.fit_views[0].index &&
            (anchorHint.candidate_count === 4 || anchorHint.candidate_count === 5) && (
              <p>
                Start at fit frame {anchorHint.index}: {anchorHint.candidate_count} possible reflections outside the
                checkerboard. Mark only dots you can identify in the original.
              </p>
            )}
          {plan.board_direction_precheck?.basis === 'unconfirmed_board_center_only' &&
            plan.board_direction_precheck.physically_validated === false &&
            plan.board_direction_precheck.status === 'more_sideways_separation_needed' && (
              <p role="status">
                Depth may be weak in these fitting views. For a stronger recording, move the club and attached board
                sideways together while keeping the entire board in view. Tilting alone may not give enough depth.
              </p>
            )}
          {roles.map((role) => (
            <p key={role}>
              {role === 'fit_views' ? 'Fitting ' : 'Independent check '}
              {plan[role].map((frame) => {
                const marked = annotations[role].some((row) => row.frame_sha256 === frame.frame_sha256);
                return (
                  <button
                    type="button"
                    key={frame.frame_sha256}
                    disabled={marked}
                    onClick={() => void load(frame.index)}
                  >
                    {role === 'fit_views' ? 'Fit' : 'Check'} frame {frame.index}
                    {marked ? ' (reviewed)' : ''}
                  </button>
                );
              })}
            </p>
          ))}
          {supplemental && (
            <p>
              {supplementalAlreadyUsed
                ? 'Additional fitting original reviewed.'
                : 'Additional fitting original for a missing dot. The two check images stay unchanged.'}{' '}
              <button
                type="button"
                disabled={!allowSupplementalFit || supplementalAlreadyUsed}
                onClick={() => void load(supplemental.index)}
              >
                Review additional fit frame {supplemental.index}
              </button>
            </p>
          )}
        </fieldset>
      )}
      <button
        type="button"
        disabled={disabled || busy || !optics || (supplemental?.index === frameIndex && !allowSupplementalFit)}
        onClick={() => void load()}
      >
        {busy ? 'Detecting checkerboard…' : `Detect board on replay frame ${frameIndex}`}
      </button>
      {error && <p role="alert">{error}</p>}
      {preview && (
        <>
          <p>
            {correction
              ? `Editing the saved observations for frame ${preview.detection.index}.`
              : `Annotation frame: ${preview.detection.index}`}
          </p>
          <div className="impact-controls__fields">
            <label>
              Board orientation
              <select
                value={orientation}
                disabled={disabled || busy || !!correction}
                onChange={(e) => {
                  setOrientation(e.target.value);
                  setConfirmed(false);
                  setSuggestions(null);
                }}
              >
                <option value="">Select an orientation to inspect</option>
                {preview.detection.board_choices.map((_, i) => (
                  <option key={i} value={i}>
                    Orientation {i + 1}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <input
                type="checkbox"
                checked={confirmed}
                disabled={disabled || busy || !choice}
                onChange={(e) => {
                  setConfirmed(e.target.checked);
                  setSuggestions(null);
                }}
              />
              I confirm the physical board origin and both axes
            </label>
            <label>
              {faceMode ? 'Face landmark to mark' : 'Marker to annotate'}
              <select value={marker} disabled={disabled} onChange={(e) => setMarker(e.target.value)}>
                {choices.map(({ id, label }) => (
                  <option key={id} value={id}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Use this frame for
              <select
                value={split}
                disabled={disabled || !!plannedRole || !!correction}
                onChange={(e) => setSplit(e.target.value as keyof AnnotationSplit)}
              >
                <option value="fit_views">Fitting</option>
                <option value="validation_views" disabled={assisted}>
                  Held-out validation
                </option>
              </select>
            </label>
          </div>
          {reservedCheck && (
            <p>
              Independent check frame: confirm the board and mark the visible {faceMode ? 'landmarks' : 'dots'} without
              suggestions.
            </p>
          )}
          {seedMarkerIds && !duplicate && !reviewByHand && (
            <div className="impact-controls__fields">
              <label>
                Confirmed marker anchor
                <select value={anchor} disabled={disabled || busy} onChange={(e) => setAnchor(e.target.value)}>
                  <option value="">Select a fully labelled frame</option>
                  {anchors.map((view) => (
                    <option key={view.frame_sha256} value={view.frame_sha256}>
                      Frame {view.index}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Marker suggestion luminance threshold
                <input
                  type="number"
                  min="1"
                  max="254"
                  step="1"
                  value={threshold}
                  disabled={disabled || busy}
                  onChange={(event) => {
                    setThreshold(event.target.value);
                    setSuggestions(null);
                  }}
                />
              </label>
              <button
                type="button"
                disabled={
                  disabled ||
                  busy ||
                  !confirmed ||
                  !validThreshold ||
                  !anchors.some((view) => view.frame_sha256 === anchor)
                }
                onClick={() => void suggest()}
              >
                {busy ? 'Reviewing reflections…' : 'Suggest marker identities'}
              </button>
            </div>
          )}
          {anchorDetection && !duplicate && (
            <div aria-label="Unlabelled anchor reflections">
              <button type="button" disabled={disabled || busy} onClick={() => void requestAnchorPixels()}>
                Find visible reflections
              </button>
              {shownAnchor && (
                <>
                  <p role="status">
                    {shownAnchor.points.length} unlabelled reflections. Confirm only a dot you can see in the original.
                    Choose its label above first. You can also mark it manually.
                  </p>
                  {shownAnchor.points.map((point, index) => (
                    <button
                      type="button"
                      key={index}
                      disabled={
                        disabled ||
                        busy ||
                        marker in points ||
                        Object.values(points).some(([x, y]) => Math.hypot(x - point[0], y - point[1]) < 2)
                      }
                      onClick={() => setPoints((old) => (marker in old ? old : { ...old, [marker]: point }))}
                    >
                      Confirm {marker} at reflection {index + 1}
                      {markerLocalizationHint(shownAnchor.basis?.[index])}
                    </button>
                  ))}
                </>
              )}
            </div>
          )}
          {fitPair && !duplicate && (
            <button type="button" disabled={disabled || busy} onClick={() => void requestFitProposals()}>
              Suggest visible fitting points
            </button>
          )}
          {fitRows && (
            <div aria-label="Fitting point suggestions">
              <p role="status">
                {fitRows.filter((row) => row.pixel_xy).length} suggested ·{' '}
                {fitRows.filter((row) => !row.pixel_xy).length} withheld. Dashed marks are suggestions only. Confirm a
                point only if it is visible in the original image.
              </p>
              {availableProposals.map(({ landmark_id, pixel_xy }) => (
                <button
                  key={landmark_id}
                  type="button"
                  disabled={disabled || busy}
                  onClick={() => {
                    if (!pixel_xy) return;
                    setPoints((old) => (landmark_id in old ? old : { ...old, [landmark_id]: pixel_xy }));
                  }}
                >
                  Confirm visible {landmark_id}
                </button>
              ))}
            </div>
          )}
          {assisted && <p>This reviewed frame is not independent held-out evidence.</p>}
          {visibleSuggestions && (
            <p role="status">
              Suggested matches: {visibleSuggestions.matches.length} · {visibleSuggestions.abstentions.length}{' '}
              unresolved. Suggestions are not observations. Click only dots you can verify.
              {visibleSuggestions.abstentions.length > 0 &&
                ` Unresolved IDs: ${visibleSuggestions.abstentions.map(([id]) => id).join(', ')}.`}
            </p>
          )}
          {laterSuggestions && assisted && confirmed && split === 'fit_views' && !duplicate && (
            <div aria-label="Confirm visible marker matches">
              <p>Verify each dot in the original before using its suggested center. You can still mark it manually.</p>
              {laterSuggestions.matches.map(({ marker_id, candidate_index, pixel_xy: [x, y] }) => {
                const [width, height] = preview.detection.image_size;
                const basis =
                  Array.isArray(laterSuggestions.localization_basis) &&
                  candidate_index !== undefined &&
                  Number.isSafeInteger(candidate_index)
                    ? laterSuggestions.localization_basis[candidate_index]
                    : undefined;
                return (
                  <button
                    key={marker_id}
                    type="button"
                    disabled={
                      disabled ||
                      busy ||
                      !choices.some(({ id }) => id === marker_id) ||
                      marker_id in points ||
                      !Number.isFinite(x) ||
                      !Number.isFinite(y) ||
                      x < 0 ||
                      y < 0 ||
                      x >= width ||
                      y >= height ||
                      Object.values(points).some(([px, py]) => Math.hypot(x - px, y - py) < 2)
                    }
                    onClick={() => setPoints((old) => (marker_id in old ? old : { ...old, [marker_id]: [x, y] }))}
                  >
                    Confirm visible {marker_id}
                    {markerLocalizationHint(isMarkerLocalizationBasis(basis) ? basis : undefined)}
                  </button>
                );
              })}
            </div>
          )}
          {initialOverlay && !duplicate && (
            <div aria-label="Confirm visible first-fit suggestions">
              <p>Verify each dot in the original before accepting its proposed center, or mark it manually.</p>
              {initialOverlay.matches.map(({ marker_id, pixel_xy: [x, y], localizationBasis }) => {
                const [width, height] = preview.detection.image_size;
                return (
                  <button
                    key={marker_id}
                    type="button"
                    disabled={
                      disabled ||
                      busy ||
                      !confirmed ||
                      !assisted ||
                      split !== 'fit_views' ||
                      !choices.some(({ id }) => id === marker_id) ||
                      marker_id in points ||
                      !Number.isFinite(x) ||
                      !Number.isFinite(y) ||
                      x < 0 ||
                      y < 0 ||
                      x >= width ||
                      y >= height ||
                      Object.values(points).some(([px, py]) => Math.hypot(x - px, y - py) < 2)
                    }
                    onClick={() => setPoints((old) => (marker_id in old ? old : { ...old, [marker_id]: [x, y] }))}
                  >
                    Confirm suggested {marker_id}
                    {markerLocalizationHint(localizationBasis)}
                  </button>
                );
              })}
            </div>
          )}
          {!faceMode && confirmed && Object.keys(points).length > 0 && (
            <div aria-label="Local dot centre review">
              <button type="button" disabled={disabled || busy} onClick={() => void requestLocalDotCentres()}>
                Review subpixel dot centres
              </button>
              {shownCentres && (
                <>
                  <p role="status">
                    {Object.keys(shownCentres).length} isolated dots refined from this image only. No fitted model was
                    used.
                    {Object.keys(points).some((label) => !(label in shownCentres)) &&
                      ` No proposal for ${Object.keys(points)
                        .filter((label) => !(label in shownCentres))
                        .join(', ')}.`}
                  </p>
                  {Object.keys(shownCentres).length > 0 && (
                    <button
                      type="button"
                      disabled={disabled || busy}
                      onClick={() => {
                        setPoints({ ...points, ...shownCentres });
                        setLocalDotReview(null);
                      }}
                    >
                      Accept visible cyan dot centres
                    </button>
                  )}
                </>
              )}
            </div>
          )}
          <div style={{ position: 'relative', width: '100%', maxWidth: '36rem' }}>
            <img
              alt={faceMode ? 'Raw saved frame for face landmark annotation' : 'Raw saved frame for marker annotation'}
              src={preview.url}
              style={{ display: 'block', width: '100%' }}
              onClick={(event) => {
                if (disabled || busy) return;
                const bounds = event.currentTarget.getBoundingClientRect();
                const [w, h] = preview.detection.image_size;
                const x = ((event.clientX - bounds.left) * w) / bounds.width;
                const y = ((event.clientY - bounds.top) * h) / bounds.height;
                if (x >= 0 && y >= 0 && x < w && y < h) {
                  setPoints((old) => ({ ...old, [marker]: [x, y] }));
                  if (advanceOnClick) {
                    const next = choices
                      .slice(choices.findIndex(({ id }) => id === marker) + 1)
                      .find(({ id }) => !(id in points));
                    if (next) setMarker(next.id);
                  }
                }
              }}
            />
            <svg
              aria-hidden="true"
              viewBox={`0 0 ${preview.detection.image_size.join(' ')}`}
              style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none' }}
            >
              {shownCentres &&
                Object.entries(shownCentres).map(([id, [x, y]]) => (
                  <circle key={id} cx={x} cy={y} r={7} stroke="#49eaff" strokeWidth={2} fill="none" />
                ))}
              {choice && (
                <>
                  <line
                    x1={choice.origin_px[0]}
                    y1={choice.origin_px[1]}
                    x2={choice.positive_x_corner_px[0]}
                    y2={choice.positive_x_corner_px[1]}
                    stroke="#ffda38"
                    strokeWidth="3"
                  />
                  <line
                    x1={choice.origin_px[0]}
                    y1={choice.origin_px[1]}
                    x2={choice.positive_y_corner_px[0]}
                    y2={choice.positive_y_corner_px[1]}
                    stroke="#49eaff"
                    strokeWidth="3"
                  />
                  {(
                    [
                      ['O', choice.origin_px],
                      ['+X', choice.positive_x_corner_px],
                      ['+Y', choice.positive_y_corner_px],
                    ] as const
                  ).map(([label, [x, y]]) => (
                    <text
                      key={label}
                      x={x}
                      y={y}
                      fill="white"
                      stroke="black"
                      strokeWidth="2"
                      paintOrder="stroke"
                      fontSize="18"
                    >
                      {label}
                    </text>
                  ))}
                </>
              )}
              {shownAnchor?.points.map(([x, y], index) => (
                <g key={index}>
                  <circle cx={x} cy={y} r={8} fill="none" stroke="#49eaff" strokeWidth="2" strokeDasharray="3 2" />
                  <text x={x + 9} y={y - 7} fill="white" stroke="black" strokeWidth="2" paintOrder="stroke">
                    {index + 1}
                  </text>
                </g>
              ))}
              {visibleSuggestions?.matches.map(({ marker_id, pixel_xy: [x, y] }) => (
                <g key={marker_id}>
                  <circle cx={x} cy={y} r={8} fill="none" stroke="#49eaff" strokeWidth="2" strokeDasharray="3 2" />
                  <text
                    x={x + 10}
                    y={y - 7}
                    fill="white"
                    stroke="black"
                    strokeWidth="2"
                    paintOrder="stroke"
                    fontSize="18"
                  >
                    {marker_id}?
                  </text>
                </g>
              ))}
              {availableProposals.map(
                ({ landmark_id, pixel_xy }) =>
                  pixel_xy && (
                    <g key={landmark_id}>
                      <circle
                        cx={pixel_xy[0]}
                        cy={pixel_xy[1]}
                        r={8}
                        fill="none"
                        stroke="#49eaff"
                        strokeWidth="2"
                        strokeDasharray="3 2"
                      />
                      <text
                        x={pixel_xy[0] + 8}
                        y={pixel_xy[1] - 8}
                        fill="white"
                        stroke="black"
                        strokeWidth="2"
                        paintOrder="stroke"
                        fontSize="18"
                      >
                        {landmark_id}?
                      </text>
                    </g>
                  )
              )}
              {Object.entries(points).map(([label, [x, y]]) => (
                <g key={label}>
                  <circle cx={x} cy={y} r={5} fill="none" stroke="#ff63cf" strokeWidth="2" />
                  <text x={x + 7} y={y} fill="white" stroke="black" strokeWidth="2" paintOrder="stroke" fontSize="18">
                    {label}
                  </text>
                </g>
              ))}
            </svg>
          </div>
          {choice && (
            <p>
              Origin ({choice.origin_px.map(Math.round).join(', ')}), +X corner (
              {choice.positive_x_corner_px.map(Math.round).join(', ')}), +Y corner (
              {choice.positive_y_corner_px.map(Math.round).join(', ')}).
            </p>
          )}
          <ul aria-label={`Clicked ${pointName} coordinates`}>
            {Object.entries(points).map(([label, point]) => (
              <li key={label}>
                {label}: {point.map((n) => n.toFixed(1)).join(', ')} px{' '}
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() =>
                    setPoints((old) => Object.fromEntries(Object.entries(old).filter(([id]) => id !== label)))
                  }
                >
                  Remove {pointName} {label}
                </button>
              </li>
            ))}
          </ul>
          {duplicate && <p>This recorded payload is already in one of the two splits.</p>}
          <button
            type="button"
            disabled={
              disabled ||
              busy ||
              !confirmed ||
              !Object.keys(points).length ||
              !!duplicate ||
              (assisted && split === 'validation_views') ||
              (correction ? !annotations[split].includes(correction.view) : annotations[split].length >= 24)
            }
            onClick={add}
          >
            {correction ? 'Save corrected frame' : 'Add annotated frame'}
          </button>
          {correction && (
            <button
              type="button"
              disabled={disabled || busy}
              onClick={() => {
                setPreview(null);
                setCorrection(null);
              }}
            >
              Cancel correction
            </button>
          )}
        </>
      )}
      <RealShotInitialMarkerReview
        recordingId={recordingId}
        optics={optics}
        annotations={annotations}
        board={split === 'fit_views' && !duplicate ? activeBoard : null}
        enabled={markerBootstrapEnabled}
        plannedFitFrames={guidedMarkerBootstrap ? plan.fit_views : undefined}
        assistedHashes={assistedHashes}
        disabled={disabled || busy}
        onReview={(review) => {
          if (!mounted.current) return;
          setInitialReview(review);
          if (review) onAssisted(review.targets.map(({ frame_sha256 }) => frame_sha256));
        }}
      />
      <p>
        {annotations.fit_views.length} fit frames · {annotations.validation_views.length} held-out frames
      </p>
      {(['fit_views', 'validation_views'] as const).map((group) => (
        <ul key={group} aria-label={group === 'fit_views' ? 'Annotated fit frames' : 'Annotated held-out frames'}>
          {annotations[group].map((row) => (
            <li key={row.frame_sha256}>
              Frame {row.index} · {Object.keys(row.marker_pixels_px).join(', ')}{' '}
              {guidedNavigation && (
                <button
                  type="button"
                  disabled={disabled || busy || !!correction}
                  onClick={() => void load(row.index, plan, { role: group, view: row })}
                >
                  Edit frame {row.index}
                </button>
              )}
              {!faceMode && optics && guidedNavigation && (
                <button
                  type="button"
                  disabled={disabled || busy || !!correction || !rigid}
                  onClick={() => void suggestPlan('repair', row.index)}
                >
                  Suggest alternative to frame {row.index}
                </button>
              )}
              <button
                type="button"
                disabled={disabled || busy || !!correction}
                onClick={() =>
                  onChange({
                    ...annotations,
                    [group]: annotations[group].filter((item) => item !== row),
                  })
                }
              >
                Remove frame {row.index}
              </button>
            </li>
          ))}
        </ul>
      ))}
    </details>
  );
}
