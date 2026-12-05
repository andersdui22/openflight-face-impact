import { useEffect, useRef, useState } from 'react';
import { RealShotInitialMarkerReview, type InitialMarkerReview } from './RealShotInitialMarkerReview';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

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
};
export type BoardView = {
  index: number;
  frame_sha256: string;
  board_pixels_px: Point[];
  marker_pixels_px: Record<string, Point>;
};
export type AnnotationSplit = { fit_views: BoardView[]; validation_views: BoardView[] };
type SuggestedMatch = { marker_id: string; pixel_xy: Point };
type Suggestions = {
  frame_sha256: string;
  matches: SuggestedMatch[];
  abstentions: [string, string][];
  physically_validated: false;
  evidence_class: 'suggested_correspondence_requires_review';
};

const ids = ['A', 'B', 'C', 'D', 'E'] as const;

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
}) {
  const [preview, setPreview] = useState<{ detection: Detected; url: string } | null>(null);
  const [orientation, setOrientation] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [marker, setMarker] = useState<string>('A');
  const [points, setPoints] = useState<Record<string, Point>>({});
  const [split, setSplit] = useState<keyof AnnotationSplit>('fit_views');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [suggestions, setSuggestions] = useState<Suggestions | null>(null);
  const [initialReview, setInitialReview] = useState<InitialMarkerReview | null>(null);
  const [anchor, setAnchor] = useState('');
  const [threshold, setThreshold] = useState('100');
  const thresholdValue = Number(threshold);
  const validThreshold = Number.isInteger(thresholdValue) && thresholdValue >= 1 && thresholdValue <= 254;
  const anchors = [...annotations.fit_views, ...annotations.validation_views].filter((view) =>
    seedMarkerIds?.every((id) => id in view.marker_pixels_px)
  );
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
  const initialTarget =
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
  const visibleSuggestions = (seedMarkerIds ? suggestions : null) ?? initialOverlay;
  const duplicate =
    preview &&
    [...annotations.fit_views, ...annotations.validation_views].some(
      (row) => row.frame_sha256 === preview.detection.frame_sha256
    );
  useEffect(() => {
    const url = preview?.url;
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [preview]);

  async function load() {
    if (!optics) return;
    setPreview(null);
    setSuggestions(null);
    setError('');
    setOrientation('');
    setConfirmed(false);
    setMarker('A');
    setPoints({});
    setBusy(true);
    try {
      if (optics.size > 64 * 1024) throw new Error('Choose an optics candidate up to 64 KiB.');
      const [detection, blob] = await Promise.all([
        setupRequest('multiview-board-annotation', {
          id: recordingId,
          index: frameIndex,
          optics_candidate_json: await optics.text(),
        }).then((result) => result.json() as Promise<Detected>),
        setupRequest('continuous-frame', { id: recordingId, index: frameIndex, view: 'raw' }).then((result) =>
          result.blob()
        ),
      ]);
      if (
        detection.index !== frameIndex ||
        !detection.requires_orientation_confirmation ||
        !detection.board_choices.length
      )
        throw new Error('The board detection did not match the selected frame.');
      if (mounted.current) {
        setPreview({ detection, url: URL.createObjectURL(blob) });
        if (assistedHashes.has(detection.frame_sha256)) setSplit('fit_views');
      }
    } catch (failure) {
      if (mounted.current) setError(failure instanceof Error ? failure.message : 'Board detection failed.');
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  async function suggest() {
    if (!optics || !preview || !choice || !confirmed || duplicate || !seedMarkerIds || !validThreshold) return;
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
      if (mounted.current) {
        setSuggestions(result);
        onAssisted([frame_sha256]);
        setSplit('fit_views');
      }
    } catch (failure) {
      if (mounted.current) setError(failure instanceof Error ? failure.message : 'Marker suggestions failed.');
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  function add() {
    if (
      !preview ||
      !choice ||
      !confirmed ||
      duplicate ||
      (assisted && split === 'validation_views') ||
      !Object.keys(points).length ||
      annotations[split].length >= 24
    )
      return;
    onChange({
      ...annotations,
      [split]: [
        ...annotations[split],
        {
          index: preview.detection.index,
          frame_sha256: preview.detection.frame_sha256,
          board_pixels_px: choice.board_pixels_px,
          marker_pixels_px: points,
        },
      ],
    });
    setPreview(null);
  }

  return (
    <details aria-label="Annotate saved calibration frames">
      <summary>Annotate saved calibration frames</summary>
      <p>
        Use the replay timeline to select a frame, then load it here. Confirm the same physical board origin and
        positive axes in every view. Click only dots you can see, and keep each letter assigned to the same physical
        dot.
      </p>
      <button type="button" disabled={disabled || busy || !optics} onClick={() => void load()}>
        {busy ? 'Detecting checkerboard…' : `Detect board on replay frame ${frameIndex}`}
      </button>
      {error && <p role="alert">{error}</p>}
      {preview && (
        <>
          <p>Annotation frame: {preview.detection.index}</p>
          <div className="impact-controls__fields">
            <label>
              Board orientation
              <select
                value={orientation}
                disabled={disabled || busy}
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
              Marker to annotate
              <select value={marker} disabled={disabled} onChange={(e) => setMarker(e.target.value)}>
                {ids.map((label) => (
                  <option key={label} value={label}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Use this frame for
              <select
                value={split}
                disabled={disabled}
                onChange={(e) => setSplit(e.target.value as keyof AnnotationSplit)}
              >
                <option value="fit_views">Fitting</option>
                <option value="validation_views" disabled={assisted}>
                  Held-out validation
                </option>
              </select>
            </label>
          </div>
          {seedMarkerIds && !duplicate && (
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
          {assisted && <p>This reviewed frame is not independent held-out evidence.</p>}
          {visibleSuggestions && (
            <p role="status">
              Suggested matches: {visibleSuggestions.matches.length} · {visibleSuggestions.abstentions.length}{' '}
              unresolved. Suggestions are not observations. Click only dots you can verify.
              {visibleSuggestions.abstentions.length > 0 &&
                ` Unresolved IDs: ${visibleSuggestions.abstentions.map(([id]) => id).join(', ')}.`}
            </p>
          )}
          <div style={{ position: 'relative', width: '100%', maxWidth: '36rem' }}>
            <img
              alt="Raw saved frame for marker annotation"
              src={preview.url}
              style={{ display: 'block', width: '100%' }}
              onClick={(event) => {
                if (disabled || busy) return;
                const bounds = event.currentTarget.getBoundingClientRect();
                const [w, h] = preview.detection.image_size;
                const x = ((event.clientX - bounds.left) * w) / bounds.width;
                const y = ((event.clientY - bounds.top) * h) / bounds.height;
                if (x >= 0 && y >= 0 && x < w && y < h) setPoints((old) => ({ ...old, [marker]: [x, y] }));
              }}
            />
            <svg
              aria-hidden="true"
              viewBox={`0 0 ${preview.detection.image_size.join(' ')}`}
              style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none' }}
            >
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
          <ul aria-label="Clicked marker coordinates">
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
                  Remove marker {label}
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
              annotations[split].length >= 24
            }
            onClick={add}
          >
            Add annotated frame
          </button>
        </>
      )}
      <RealShotInitialMarkerReview
        recordingId={recordingId}
        optics={optics}
        annotations={annotations}
        board={activeBoard}
        enabled={rigid && !seedMarkerIds}
        assistedHashes={assistedHashes}
        disabled={disabled || busy}
        onReview={(review) => {
          if (!mounted.current) return;
          setInitialReview(review);
          if (review) {
            onAssisted(review.targets.map(({ frame_sha256 }) => frame_sha256));
            setSplit('fit_views');
          }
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
              <button
                type="button"
                disabled={disabled}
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
