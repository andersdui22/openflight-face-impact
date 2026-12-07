import { useRef, useState, type FormEvent, type PointerEvent } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

type Mode = Record<string, unknown> & { width: number; height: number };
type Frame = { index: number; sha256?: string };
type Endpoint = {
  index: number;
  sha256: string;
  status: string;
  reason: string | null;
  roi_xyxy: [number, number, number, number];
  samples_xy_px: [number, number][];
  original_png_base64: string;
  partial_subpixel_comparison?: {
    status: 'interpolated_visible_edges_only';
    edges: { interpolated_xy_px: [number, number] }[];
  };
  occlusion_xyxy?: [number, number, number, number];
};
type Review = {
  recording_id: string;
  status: string;
  endpoints: [Endpoint, Endpoint];
  physically_validated: false;
};

function numbers(raw: FormDataEntryValue | null, length: number) {
  const parts = String(raw ?? '')
    .trim()
    .split(/[\s,]+/)
    .filter(Boolean);
  const values = parts.map(Number);
  if (values.length !== length || !values.every(Number.isFinite)) {
    throw new Error(`Enter ${length} finite numbers in each review field as shown.`);
  }
  return values;
}

type Point = [number, number];
export type OpticalRimGuide = {
  recordingId: string;
  frames: { index: number; sha256: string; hints: Point[] }[];
};
type Roi = [number, number, number, number];
type Preview = { index: number; sha256: string; uri: string };

function originalPixel(event: PointerEvent<SVGSVGElement>, width: number, height: number): Point {
  const box = event.currentTarget.getBoundingClientRect();
  return [
    Math.max(0, Math.min(width, Math.round(((event.clientX - box.left) * width) / box.width))),
    Math.max(0, Math.min(height, Math.round(((event.clientY - box.top) * height) / box.height))),
  ];
}

function between(a: Point, b: Point): Roi {
  return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
}

function RimFrame({
  preview,
  width,
  height,
  coordinates,
  reviewed,
  disabled,
  occlusionLabel = 'amber is the excluded box',
  onBox,
}: {
  preview: Preview;
  width: number;
  height: number;
  coordinates: string;
  reviewed?: Endpoint;
  disabled: boolean;
  occlusionLabel?: string;
  onBox: (box: string) => void;
}) {
  const start = useRef<{ pointer: number; pixel: Point } | null>(null);
  const [draft, setDraft] = useState<Roi | null>(null);
  const [selectionError, setSelectionError] = useState('');
  const values = coordinates
    .split(/[\s,]+/)
    .filter(Boolean)
    .map(Number);
  const selected =
    values.length === 4 &&
    values.every(Number.isInteger) &&
    values[0] >= 0 &&
    values[1] >= 0 &&
    values[2] <= width &&
    values[3] <= height &&
    values[2] > values[0] &&
    values[3] > values[1]
      ? values
      : null;
  const rectangle = draft ?? selected;
  const occlusion = reviewed?.occlusion_xyxy;
  function cancel() {
    start.current = null;
    setDraft(null);
  }
  return (
    <figure style={{ margin: 0, flex: '0 1 20rem', maxWidth: '100%' }}>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        width="320"
        style={{ display: 'block', maxWidth: '100%', touchAction: 'none', cursor: disabled ? 'auto' : 'crosshair' }}
        role="img"
        aria-label={`Original frame ${preview.index} with diagnostic rim overlay`}
        onPointerDown={(event) => {
          if (disabled || start.current || event.button !== 0) return;
          event.stopPropagation();
          const pixel = originalPixel(event, width, height);
          event.currentTarget.setPointerCapture(event.pointerId);
          start.current = { pointer: event.pointerId, pixel };
          setSelectionError('');
          setDraft(between(pixel, pixel));
        }}
        onPointerMove={(event) => {
          if (start.current?.pointer === event.pointerId) {
            event.stopPropagation();
            setDraft(between(start.current.pixel, originalPixel(event, width, height)));
          }
        }}
        onPointerUp={(event) => {
          if (start.current?.pointer !== event.pointerId) return;
          event.stopPropagation();
          const box = between(start.current.pixel, originalPixel(event, width, height));
          cancel();
          if (box[2] - box[0] < 9 || box[3] - box[1] < 9) {
            setSelectionError('Draw a box at least 9 pixels wide and high.');
            return;
          }
          onBox(box.join(', '));
        }}
        onPointerCancel={cancel}
        onLostPointerCapture={cancel}
      >
        <image href={preview.uri} width={width} height={height} />
        {rectangle && (
          <rect
            x={rectangle[0]}
            y={rectangle[1]}
            width={rectangle[2] - rectangle[0]}
            height={rectangle[3] - rectangle[1]}
            fill="none"
            stroke="#54acf8"
          />
        )}
        {!draft && occlusion && (
          <rect
            x={occlusion[0]}
            y={occlusion[1]}
            width={occlusion[2] - occlusion[0]}
            height={occlusion[3] - occlusion[1]}
            fill="none"
            stroke="#e99036"
            strokeDasharray="4 2"
          />
        )}
        {!draft &&
          reviewed?.samples_xy_px.map(([x, y]) => <circle key={`${x},${y}`} cx={x} cy={y} r="1.5" fill="#e6cf42" />)}
        {!draft && reviewed?.partial_subpixel_comparison?.status === 'interpolated_visible_edges_only' && (
          <g aria-label="Interpolated comparison, not observed pixels">
            {reviewed.partial_subpixel_comparison.edges.map(({ interpolated_xy_px: [x, y] }, index) => (
              <circle key={index} cx={x} cy={y} r="2.1" fill="none" stroke="#62e7ff" strokeWidth="0.8" />
            ))}
          </g>
        )}
      </svg>
      <figcaption>
        Frame {preview.index} · SHA-256 {preview.sha256.slice(0, 12)}
        {' · '}
        {reviewed
          ? (reviewed.reason ??
            (occlusion
              ? `${reviewed.samples_xy_px.length} visible partial rim samples; ${occlusionLabel}`
              : `${reviewed.samples_xy_px.length} candidate raster samples`))
          : 'Drag to set the blue box'}
        {reviewed?.partial_subpixel_comparison?.status === 'interpolated_visible_edges_only' &&
          ' · Cyan rings: interpolated visible edges only, not observed pixels'}
      </figcaption>
      {selectionError && <p role="status">{selectionError}</p>}
    </figure>
  );
}

function readPartial(fields: FormData, prefix: string) {
  if (!fields.has(`${prefix}-visible-occluder`)) return null;
  return {
    center_radius_px: numbers(fields.get(`${prefix}-center-radius`), 3),
    occlusion_xyxy: numbers(fields.get(`${prefix}-occlusion`), 4),
    confirmed_visible_occluder: true,
  };
}

function PartialFields({ endpoint, prefix }: { endpoint: string; prefix: string }) {
  const [enabled, setEnabled] = useState(false);
  return (
    <fieldset>
      <legend>{endpoint} frame</legend>
      <label>
        <input
          type="checkbox"
          name={`${prefix}-visible-occluder`}
          checked={enabled}
          onChange={(event) => setEnabled(event.target.checked)}
        />
        I can identify the visible obstruction in the {endpoint.toLowerCase()} frame
      </label>
      {enabled && (
        <>
          <label>
            {endpoint} frame independent center X, Y, radius (px)
            <input name={`${prefix}-center-radius`} required />
          </label>
          <label>
            {endpoint} frame occlusion box X0, Y0, X1, Y1
            <input name={`${prefix}-occlusion`} required />
          </label>
        </>
      )}
    </fieldset>
  );
}

function pngData(blob: Blob): Promise<string> {
  if (blob.type !== 'image/png') throw new Error('The original replay frame is not a PNG.');
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error('The original replay frame could not be read.'));
    reader.readAsDataURL(blob);
  });
}

export function RealShotOpticalRimReview({
  recording,
  onGuide,
}: {
  recording: { id: string; mode: Mode; frames: Frame[] };
  onGuide?: (guide: OpticalRimGuide) => void;
}) {
  const [first, setFirst] = useState('');
  const [boxes, setBoxes] = useState<[string, string]>(['', '']);
  const [previews, setPreviews] = useState<Preview[]>([]);
  const [result, setResult] = useState<Review | null>(null);
  const [sentGuide, setSentGuide] = useState<Review | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const { width, height } = recording.mode;

  const hintFrames =
    result?.endpoints
      .filter(
        (row) =>
          row.status === 'candidate_requires_optical_review' ||
          row.status === 'partial_candidate_requires_optical_review'
      )
      .map((row) => ({
        index: row.index,
        sha256: row.sha256,
        hints: row.samples_xy_px
          .filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y) && x >= 0 && x < width && y >= 0 && y < height)
          .slice(0, 256),
      }))
      .filter((row) => row.hints.length > 0) ?? [];

  function chosenFrames() {
    const [left] = numbers(first, 1);
    const entries = recording.frames.slice(left, left + 2);
    if (!Number.isInteger(left) || left < 0 || entries.length !== 2) {
      throw new Error('Choose a first frame which has a next saved frame.');
    }
    return entries.map(({ index, sha256 }) => {
      if (!sha256) throw new Error('The original frame checksums are not available.');
      return { index, sha256 };
    });
  }

  async function loadOriginals() {
    setBusy(true);
    setResult(null);
    setError('');
    try {
      const raw = await Promise.all(
        chosenFrames().map(async (entry) => ({
          ...entry,
          uri: await pngData(
            await (
              await setupRequest('continuous-frame', {
                id: recording.id,
                index: entry.index,
                view: 'raw',
              })
            ).blob()
          ),
        }))
      );
      setPreviews(raw);
    } catch (failure) {
      setPreviews([]);
      setError(failure instanceof Error ? failure.message : 'Original saved frames unavailable.');
    } finally {
      setBusy(false);
    }
  }

  function editBox(position: number, value: string) {
    setBoxes((previous) => (position ? [previous[0], value] : [value, previous[1]]));
    if (result && !previews.length) {
      setPreviews(
        result.endpoints.map((row) => ({
          index: row.index,
          sha256: row.sha256,
          uri: `data:image/png;base64,${row.original_png_base64}`,
        }))
      );
    }
    setResult(null);
    setError('');
  }

  async function inspect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setResult(null);
    setError('');
    setBusy(true);
    try {
      const entries = chosenFrames();
      const partial = ['left', 'right'].map((prefix) => readPartial(fields, prefix));
      const reply: Review = await (
        await setupRequest('continuous-rim-review', {
          id: recording.id,
          mode: recording.mode,
          indexes: entries.map(({ index }) => index),
          frame_sha256: entries.map(({ sha256 }) => sha256),
          independent_roi_xyxy: [numbers(fields.get('left'), 4), numbers(fields.get('right'), 4)],
          thresholds: numbers(fields.get('levels'), 3),
          radius_range_px: numbers(fields.get('radii'), 2),
          clip_level: numbers(fields.get('clip'), 1)[0],
          ...(partial.some(Boolean) ? { partial_endpoints: partial } : {}),
        })
      ).json();
      if (
        reply.recording_id !== recording.id ||
        reply.physically_validated !== false ||
        reply.endpoints.length !== 2 ||
        reply.endpoints.some((row, index) => row.index !== entries[index].index || row.sha256 !== entries[index].sha256)
      ) {
        throw new Error('Rim review does not match the selected saved frames.');
      }
      setResult(reply);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Saved rim review unavailable.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details aria-label="Diagnostic optical rim review">
      <summary>Inspect optical rim candidates</summary>
      <p>
        Load the original saved pair and drag a box over each image, or enter the exact box coordinates below. Use a
        radius interval from an independent setup reference, not a thresholded highlight. These are raster candidates
        only, not verified ball edges, contact times or physical Face Impact.
      </p>
      <form onSubmit={(event) => void inspect(event)} onChange={() => setResult(null)}>
        <fieldset className="impact-controls__fields" disabled={busy || recording.frames.length < 2}>
          <label>
            First saved frame
            <input
              name="first"
              type="number"
              min="0"
              max={recording.frames.length - 2}
              required
              value={first}
              onChange={(event) => {
                setFirst(event.target.value);
                setBoxes(['', '']);
                setPreviews([]);
                setResult(null);
                setError('');
              }}
            />
          </label>
          <button type="button" disabled={!first} onClick={() => void loadOriginals()}>
            Load original pair
          </button>
          <label>
            First frame box X0, Y0, X1, Y1{' '}
            <input name="left" required value={boxes[0]} onChange={(event) => editBox(0, event.target.value)} />
          </label>
          <label>
            Next frame box X0, Y0, X1, Y1{' '}
            <input name="right" required value={boxes[1]} onChange={(event) => editBox(1, event.target.value)} />
          </label>
          <label>
            Three ascending luma levels <input name="levels" required />
          </label>
          <label>
            Independent minimum and maximum radius (px) <input name="radii" required />
          </label>
          <label>
            Clipping code for the saved raster <input name="clip" type="number" min="1" max="255" required />
          </label>
          <details>
            <summary>Review visible edges around a known obstruction</summary>
            <p>
              Optional. Use a center and radius from an independent reference, and mark only an obstruction you can
              actually identify in the original frame. Do not mask an area merely because it is dark.
            </p>
            <PartialFields key={`left-${first}`} endpoint="First" prefix="left" />
            <PartialFields key={`right-${first}`} endpoint="Next" prefix="right" />
          </details>
          <button type="submit">{busy ? 'Inspecting saved pair' : 'Inspect saved pair'}</button>
        </fieldset>
      </form>
      {error && <p role="alert">{error}</p>}
      {result && (
        <p role="status">
          {result.status === 'pair_candidates_only'
            ? 'Two review-only candidates. Optical ball identity is not confirmed.'
            : 'Pair withheld. Inspect the reason for each saved frame.'}
        </p>
      )}
      {onGuide && hintFrames.length > 0 && (
        <>
          <button
            type="button"
            onClick={() => {
              onGuide({ recordingId: recording.id, frames: hintFrames });
              setSentGuide(result);
            }}
          >
            Show diagnostic hints in contact review
          </button>
          {sentGuide === result && (
            <p>
              Hints are ready in “Build a contact review from original frames” when you open the matching originals.
            </p>
          )}
        </>
      )}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem' }}>
        {(result
          ? result.endpoints.map((row) => ({
              index: row.index,
              sha256: row.sha256,
              uri: `data:image/png;base64,${row.original_png_base64}`,
            }))
          : previews
        ).map((preview, position) => (
          <RimFrame
            key={preview.index}
            preview={preview}
            width={width}
            height={height}
            coordinates={boxes[position]}
            disabled={busy}
            reviewed={result?.endpoints[position]}
            onBox={(value) => editBox(position, value)}
          />
        ))}
      </div>
    </details>
  );
}

type NativeScope = {
  recording_id: string;
  profile_revision: string;
  target_frame_index: number;
  target_payload_sha256: string;
  physically_validated: false;
  archived: false;
};

type NativeForeground = NativeScope & {
  status: 'foreground_suggestion_only';
  suggestion: { xyxy: Roi; operator_confirmation_required: true; physically_validated: false } | null;
};

type NativeComparison = NativeScope & {
  status: 'conditional_visible_rim_review';
  address_frame_indexes: number[];
  sensor_contact_time_known: false;
  review: {
    candidate: {
      samples_xy_px: Point[];
      subpixel?: { edges: { interpolated_xy_px: Point }[] } | null;
    };
  };
};

type NativePartialMarkers = NativeScope & {
  status: 'conditional_partial_marker_review';
  sensor_contact_time_known: false;
  frame_indexes: [number, number, number];
  delivery_sequences: [number, number, number];
  original_luma_sha256: [string, string, string];
  conditional_marker_ids: [string, string, string];
  observed_pixels_px: [Point, Point, Point];
  phase_sample_span: [number, number];
  independent_holdout_errors_px: [number, number, number];
};

type PoseImpact = { x_mm: number; y_mm: number };
type NativePoseComparison = NativeScope & {
  status: 'conditional_pose_path_comparison';
  sensor_contact_time_known: false;
  frame_indexes: [number, number, number];
  comparison: {
    baseline: PoseImpact | null;
    baseline_reason: string | null;
    three_pose: PoseImpact | null;
    three_pose_reason: string | null;
  };
};

type RimStressSummary = {
  attempted: number;
  supported: number;
  largest_supported_shift_mm: number | null;
};

type NativeRimStress = NativeScope & {
  status: 'conditional_ball_rim_stress';
  sensor_contact_time_known: false;
  frame_indexes: [number, number];
  size_shifts: RimStressSummary;
  sector_omissions: RimStressSummary;
};

function validRimStress(group: RimStressSummary | undefined, max: number) {
  return (
    !!group &&
    Number.isInteger(group.attempted) &&
    Number.isInteger(group.supported) &&
    group.attempted >= group.supported &&
    group.attempted <= max &&
    group.supported >= 0 &&
    (group.supported > 0
      ? group.largest_supported_shift_mm !== null &&
        Number.isFinite(group.largest_supported_shift_mm) &&
        group.largest_supported_shift_mm >= 0
      : group.largest_supported_shift_mm === null)
  );
}

function RimStressResult({ label, group }: { label: string; group: RimStressSummary }) {
  return (
    <p>
      {label}: {group.supported} of {group.attempted} scenarios still qualified.{' '}
      {group.largest_supported_shift_mm === null
        ? 'No supported shift to report.'
        : `Largest supported shift: ${group.largest_supported_shift_mm.toFixed(2)} mm.`}
    </p>
  );
}

type SubpixelVariant = { baseline: PoseImpact | null; alternative: PoseImpact | null; withheld_reason: string | null };
type SamplingDensityReview = {
  frames: { frame_index: number; original_count: number; center_delta_mm: number }[];
  withheld_reason: string | null;
  physically_validated: false;
};

type NativeSubpixelComparison = NativeScope & {
  status: 'conditional_subpixel_comparison';
  sensor_contact_time_known: false;
  frame_indexes: [number, number];
  comparison: {
    marker_pose: SubpixelVariant;
    ball_rim: SubpixelVariant & { sampling_density?: SamplingDensityReview };
    joint_pose_and_rim?: SubpixelVariant;
    clipped_marker_pose?: SubpixelVariant & { clipped_lobes_supported: number };
  };
};

function validSubpixelVariant(value?: SubpixelVariant) {
  return (
    !!value &&
    (value.baseline === null || finitePoseImpact(value.baseline)) &&
    (value.alternative === null
      ? typeof value.withheld_reason === 'string' && value.withheld_reason.length > 0
      : finitePoseImpact(value.alternative) && finitePoseImpact(value.baseline))
  );
}

function SubpixelVariantSummary({ label, variant }: { label: string; variant: SubpixelVariant }) {
  const change =
    variant.alternative && variant.baseline
      ? Math.hypot(variant.alternative.x_mm - variant.baseline.x_mm, variant.alternative.y_mm - variant.baseline.y_mm)
      : null;
  return (
    <p>
      {label}:{' '}
      {change === null ? `Withheld. ${variant.withheld_reason}` : `Conditional model change ${change.toFixed(2)} mm.`}
    </p>
  );
}

function SamplingDensitySummary({ result, indexes }: { result: SamplingDensityReview; indexes: [number, number] }) {
  if (result === null || result.physically_validated !== false || !Array.isArray(result.frames))
    return <p>Ball rim sampling: No matching diagnostic for these originals.</p>;
  if (result.frames.length === 0 && typeof result.withheld_reason === 'string' && result.withheld_reason.trim())
    return <p>Ball rim sampling: Withheld. {result.withheld_reason}</p>;
  if (
    result.withheld_reason !== null ||
    result.frames.length !== 2 ||
    !result.frames.every(
      (row, i) =>
        row &&
        row.frame_index === indexes[i] &&
        Number.isSafeInteger(row.original_count) &&
        row.original_count >= 5 &&
        Number.isFinite(row.center_delta_mm) &&
        row.center_delta_mm >= 0
    )
  )
    return <p>Ball rim sampling: No matching diagnostic for these originals.</p>;
  return (
    <div>
      <p>Ball rim sampling: The same edge pixels, weighted by direction instead of equally.</p>
      {result.frames.map((row) => (
        <p key={row.frame_index}>
          Frame {row.frame_index}: estimated ball center changed by {row.center_delta_mm.toFixed(2)} mm.
        </p>
      ))}
      <p>This is a difference between two ball models, not measured error or strike-point movement.</p>
    </div>
  );
}

function finitePoseImpact(impact: PoseImpact | null): impact is PoseImpact {
  return impact != null && Number.isFinite(impact.x_mm) && Number.isFinite(impact.y_mm);
}

export function NativeReplayPartialRim({
  recordingId,
  mode,
  original,
  clubId,
  clubProfile,
  revision,
}: {
  recordingId: string;
  mode: Mode;
  original: { index: number; sha256: string };
  clubId: string;
  clubProfile: object;
  revision: string;
}) {
  const [preview, setPreview] = useState<Preview>();
  const [selection, setSelection] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [suggestionNote, setSuggestionNote] = useState('');
  const [result, setResult] = useState<NativeComparison>();
  const [partialMarkers, setPartialMarkers] = useState<NativePartialMarkers>();
  const [partialError, setPartialError] = useState('');
  const [poseComparison, setPoseComparison] = useState<NativePoseComparison>();
  const [rimStress, setRimStress] = useState<NativeRimStress>();
  const [rimStressError, setRimStressError] = useState('');
  const [poseError, setPoseError] = useState('');
  const [subpixel, setSubpixel] = useState<NativeSubpixelComparison>();
  const [subpixelError, setSubpixelError] = useState('');
  const [reviewClippedWings, setReviewClippedWings] = useState(false);
  const [allowEarlierAddress, setAllowEarlierAddress] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const { width, height } = mode;
  const rectangle = selection
    .split(/[\s,]+/)
    .filter(Boolean)
    .map(Number);
  const validBox = boxIsValid(rectangle);
  const scope = {
    id: recordingId,
    club_id: clubId,
    club_profile: clubProfile,
    target_frame_index: original.index,
    target_payload_sha256: original.sha256,
  };

  function boxIsValid(box: number[]): boolean {
    return (
      box.length === 4 &&
      box.every(Number.isInteger) &&
      box[0] >= 0 &&
      box[1] >= 0 &&
      box[2] <= width &&
      box[3] <= height &&
      box[2] > box[0] &&
      box[3] > box[1]
    );
  }

  function matchesOriginal(reply: NativeScope) {
    return (
      reply.recording_id === recordingId &&
      reply.target_frame_index === original.index &&
      reply.target_payload_sha256 === original.sha256 &&
      reply.profile_revision === revision &&
      reply.physically_validated === false &&
      reply.archived === false
    );
  }

  function changeBox(value: string) {
    setSelection(value);
    setSuggestionNote('');
    setConfirmed(false);
    setResult(undefined);
    setError('');
  }

  async function load() {
    setBusy(true);
    setError('');
    changeBox('');
    try {
      const response = await setupRequest('continuous-frame', {
        id: recordingId,
        index: original.index,
        view: 'raw',
      });
      setPreview({ ...original, uri: await pngData(await response.blob()) });
    } catch (failure) {
      setPreview(undefined);
      setError(failure instanceof Error ? failure.message : 'Original saved frame unavailable.');
    } finally {
      setBusy(false);
    }
  }

  async function suggest() {
    if (!preview) return;
    setBusy(true);
    setError('');
    setSuggestionNote('');
    try {
      const reply: NativeForeground = await (
        await setupRequest('continuous-native-partial-rim-review', {
          ...scope,
          operation: 'suggest_foreground',
          ...(allowEarlierAddress && { allow_earlier_address: true }),
        })
      ).json();
      if (!matchesOriginal(reply) || reply.status !== 'foreground_suggestion_only') {
        throw new Error('Suggestion does not match the saved frame and original calibration.');
      }
      if (!reply.suggestion) {
        setSuggestionNote('No single foreground suggestion. You can mark what you see instead.');
        return;
      }
      if (
        reply.suggestion.operator_confirmation_required !== true ||
        reply.suggestion.physically_validated !== false ||
        !Array.isArray(reply.suggestion.xyxy) ||
        !boxIsValid(reply.suggestion.xyxy)
      )
        throw new Error('An unconfirmed box could not be displayed for this original.');
      changeBox(reply.suggestion.xyxy.join(', '));
      setSuggestionNote('Unconfirmed suggestion. Check it against the original and adjust if needed.');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Foreground suggestion unavailable.');
    } finally {
      setBusy(false);
    }
  }

  async function review() {
    if (!preview || !confirmed || !validBox) return;
    setBusy(true);
    setError('');
    setResult(undefined);
    try {
      const reply: NativeComparison = await (
        await setupRequest('continuous-native-partial-rim-review', {
          ...scope,
          observed_occlusion_xyxy: rectangle,
          confirmed_visible_occluder: true,
          ...(allowEarlierAddress && { allow_earlier_address: true }),
        })
      ).json();
      if (
        !matchesOriginal(reply) ||
        reply.status !== 'conditional_visible_rim_review' ||
        reply.sensor_contact_time_known !== false ||
        !Array.isArray(reply.address_frame_indexes) ||
        reply.address_frame_indexes.length !== 3 ||
        !reply.address_frame_indexes.every(
          (index, offset) =>
            Number.isSafeInteger(index) &&
            index >= Math.max(0, original.index - (allowEarlierAddress ? 8 : 3)) &&
            index < original.index &&
            index === reply.address_frame_indexes[0] + offset
        )
      )
        throw new Error('Review does not match the saved frame and original calibration.');
      setResult(reply);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Conditional optical review unavailable.');
    } finally {
      setBusy(false);
    }
  }

  async function reviewPartialMarkers() {
    setBusy(true);
    setPartialMarkers(undefined);
    setPartialError('');
    try {
      const reply: NativePartialMarkers = await (
        await setupRequest('continuous-native-partial-rim-review', { ...scope, operation: 'review_partial_markers' })
      ).json();
      const bounds = reply.phase_sample_span;
      if (
        !matchesOriginal(reply) ||
        reply.status !== 'conditional_partial_marker_review' ||
        reply.sensor_contact_time_known !== false ||
        !Array.isArray(reply.frame_indexes) ||
        reply.frame_indexes.length !== 3 ||
        !reply.frame_indexes.every((frame, offset) => frame === original.index + offset - 1) ||
        !Array.isArray(reply.delivery_sequences) ||
        reply.delivery_sequences.length !== 3 ||
        !reply.delivery_sequences.every(
          (sequence, offset) =>
            Number.isSafeInteger(sequence) && sequence >= 0 && sequence === reply.delivery_sequences[0] + offset
        ) ||
        !Array.isArray(reply.original_luma_sha256) ||
        new Set(reply.original_luma_sha256).size !== 3 ||
        reply.original_luma_sha256.length !== 3 ||
        !reply.original_luma_sha256.every((digest) => typeof digest === 'string' && /^[a-f0-9]{64}$/.test(digest)) ||
        !Array.isArray(reply.conditional_marker_ids) ||
        new Set(reply.conditional_marker_ids).size !== 3 ||
        reply.conditional_marker_ids.length !== 3 ||
        !reply.conditional_marker_ids.every((id) => typeof id === 'string' && id.trim().length > 0) ||
        !Array.isArray(reply.observed_pixels_px) ||
        reply.observed_pixels_px.length !== 3 ||
        !reply.observed_pixels_px.every(
          (point) =>
            Array.isArray(point) &&
            point.length === 2 &&
            point.every((value, axis) => Number.isFinite(value) && value >= 0 && value < [width, height][axis])
        ) ||
        !Array.isArray(bounds) ||
        bounds.length !== 2 ||
        !bounds.every(Number.isFinite) ||
        !(0 < bounds[0] && bounds[0] <= bounds[1] && bounds[1] < 1) ||
        !Array.isArray(reply.independent_holdout_errors_px) ||
        reply.independent_holdout_errors_px.length !== 3 ||
        !reply.independent_holdout_errors_px.every((error) => Number.isFinite(error) && error >= 0)
      )
        throw new Error('Marker review does not match the saved originals and calibration.');
      setPartialMarkers(reply);
    } catch (failure) {
      setPartialError(failure instanceof Error ? failure.message : 'Conditional marker review unavailable.');
    } finally {
      setBusy(false);
    }
  }

  async function comparePosePaths(neighbor: 'prior' | 'following') {
    setBusy(true);
    setPoseError('');
    setPoseComparison(undefined);
    try {
      const reply: NativePoseComparison = await (
        await setupRequest('continuous-native-partial-rim-review', {
          ...scope,
          operation: 'compare_pose_paths',
          ...(neighbor === 'following' && { pose_neighbor: 'following' }),
        })
      ).json();
      const firstIndex = original.index - (neighbor === 'prior' ? 1 : 0);
      if (
        !matchesOriginal(reply) ||
        reply.status !== 'conditional_pose_path_comparison' ||
        reply.sensor_contact_time_known !== false ||
        !Array.isArray(reply.frame_indexes) ||
        reply.frame_indexes.length !== 3 ||
        reply.frame_indexes.some((frame, offset) => frame !== firstIndex + offset) ||
        !reply.comparison ||
        (reply.comparison.baseline !== null && !finitePoseImpact(reply.comparison.baseline)) ||
        (reply.comparison.three_pose !== null && !finitePoseImpact(reply.comparison.three_pose))
      )
        throw new Error('Pose comparison does not match the saved originals and calibration.');
      setPoseComparison(reply);
    } catch (failure) {
      setPoseError(failure instanceof Error ? failure.message : 'Conditional pose comparison unavailable.');
    } finally {
      setBusy(false);
    }
  }

  async function stressBallRim() {
    setBusy(true);
    setRimStress(undefined);
    setRimStressError('');
    try {
      const reply: NativeRimStress = await (
        await setupRequest('continuous-native-partial-rim-review', { ...scope, operation: 'stress_ball_rim' })
      ).json();
      if (
        !matchesOriginal(reply) ||
        reply.status !== 'conditional_ball_rim_stress' ||
        reply.sensor_contact_time_known !== false ||
        !Array.isArray(reply.frame_indexes) ||
        reply.frame_indexes.length !== 2 ||
        reply.frame_indexes[0] !== original.index ||
        reply.frame_indexes[1] !== original.index + 1 ||
        !validRimStress(reply.size_shifts, 4) ||
        !validRimStress(reply.sector_omissions, 8)
      )
        throw new Error('Ball rim stress results do not match these saved originals.');
      setRimStress(reply);
    } catch (failure) {
      setRimStressError(failure instanceof Error ? failure.message : 'Ball rim stress unavailable.');
    } finally {
      setBusy(false);
    }
  }

  async function compareSubpixel() {
    setBusy(true);
    setSubpixel(undefined);
    setSubpixelError('');
    try {
      const reply: NativeSubpixelComparison = await (
        await setupRequest('continuous-native-partial-rim-review', {
          ...scope,
          operation: 'compare_subpixel',
          ...(reviewClippedWings && { review_clipped_marker_wings: true }),
        })
      ).json();
      const clipped = reply.comparison?.clipped_marker_pose;
      if (
        !matchesOriginal(reply) ||
        reply.status !== 'conditional_subpixel_comparison' ||
        reply.sensor_contact_time_known !== false ||
        !Array.isArray(reply.frame_indexes) ||
        reply.frame_indexes.length !== 2 ||
        reply.frame_indexes[0] !== original.index ||
        reply.frame_indexes[1] !== original.index + 1 ||
        !validSubpixelVariant(reply.comparison?.marker_pose) ||
        !validSubpixelVariant(reply.comparison?.ball_rim) ||
        (reply.comparison.joint_pose_and_rim !== undefined &&
          (!validSubpixelVariant(reply.comparison.joint_pose_and_rim) ||
            (reply.comparison.joint_pose_and_rim.alternative !== null &&
              (!reply.comparison.marker_pose.alternative || !reply.comparison.ball_rim.alternative)))) ||
        (reviewClippedWings &&
          (!validSubpixelVariant(clipped) ||
            !clipped ||
            !Number.isSafeInteger(clipped.clipped_lobes_supported) ||
            clipped.clipped_lobes_supported < 0 ||
            clipped.clipped_lobes_supported > 10 ||
            (clipped.alternative !== null && clipped.clipped_lobes_supported === 0)))
      )
        throw new Error('Subpixel comparison does not match the saved originals and calibration.');
      setSubpixel(reply);
    } catch (failure) {
      setSubpixelError(failure instanceof Error ? failure.message : 'Conditional subpixel comparison unavailable.');
    } finally {
      setBusy(false);
    }
  }

  const chord = poseComparison?.comparison.baseline;
  const third = poseComparison?.comparison.three_pose;
  const separation = chord && third ? Math.hypot(chord.x_mm - third.x_mm, chord.y_mm - third.y_mm) : null;

  const edges = result?.review.candidate.subpixel?.edges;
  const overlay: Endpoint | undefined =
    result && preview
      ? {
          index: original.index,
          sha256: original.sha256,
          status: 'partial_candidate_requires_optical_review',
          reason: null,
          roi_xyxy: [0, 0, width, height],
          original_png_base64: '',
          occlusion_xyxy: [rectangle[0], rectangle[1], rectangle[2], rectangle[3]],
          samples_xy_px: result.review.candidate.samples_xy_px,
          ...(edges && { partial_subpixel_comparison: { status: 'interpolated_visible_edges_only', edges } }),
        }
      : undefined;

  return (
    <details aria-label="Calibrated partial rim review">
      <summary>Review visible ball edge with saved calibration</summary>
      <p>
        Uses the saved last stationary frame and three independent earlier address images. Drag a box over foreground
        you actually see. This does not save a measurement, fill a hidden contour, or change the shot result.
      </p>
      <details aria-label="Three-marker Replay review">
        <summary>Check three visible club markers</summary>
        <p>
          Checks whether three strong pixel observations agree with poses fitted independently in both adjacent
          originals.
        </p>
        <button type="button" disabled={busy} onClick={() => void reviewPartialMarkers()}>
          Check the last stationary frame
        </button>
        {partialError && <p role="alert">{partialError}</p>}
        {partialMarkers && (
          <div role="status">
            <p>Original frames {partialMarkers.frame_indexes.join(', ')}. Detected pixels with conditional labels:</p>
            <ul>
              {partialMarkers.observed_pixels_px.map(([x, y], i) => (
                <li key={partialMarkers.conditional_marker_ids[i]}>
                  {partialMarkers.conditional_marker_ids[i]}: ({x.toFixed(1)}, {y.toFixed(1)}) px
                </li>
              ))}
            </ul>
            <p>
              Largest held-out dot discrepancy: {Math.max(...partialMarkers.independent_holdout_errors_px).toFixed(2)}{' '}
              px.
            </p>
            <p>
              No missing dot or physical impact is inferred. This model does not provide sensor timing or change the
              shot.
            </p>
          </div>
        )}
      </details>
      <details aria-label="Contact pose model comparison">
        <summary>Compare two and three observed club poses</summary>
        <p>
          Uses the same two ball observations in each model. Choose one additional original club pose before or after
          the pair to see how the modeled contact can change. Frame order is not sensor timing, and this comparison does
          not update the shot.
        </p>
        <button type="button" disabled={busy} onClick={() => void comparePosePaths('prior')}>
          Use earlier pose
        </button>{' '}
        <button type="button" disabled={busy} onClick={() => void comparePosePaths('following')}>
          Use later pose
        </button>
        {poseError && <p role="alert">{poseError}</p>}
        {poseComparison && (
          <div role="status">
            <p>Separate comparison from original frames {poseComparison.frame_indexes.join(', ')}.</p>
            {separation !== null ? (
              <p>
                Conditional contact estimates differ by {separation.toFixed(1)} mm. This is not a measurement
                uncertainty bound.
              </p>
            ) : (
              <>
                {!chord && (
                  <p>
                    Two-pose result withheld: {poseComparison.comparison.baseline_reason ?? 'insufficient evidence'}.
                  </p>
                )}
                {!third && (
                  <p>
                    Three-pose result withheld: {poseComparison.comparison.three_pose_reason ?? 'insufficient evidence'}
                    .
                  </p>
                )}
              </>
            )}
          </div>
        )}
      </details>
      <details aria-label="Native subpixel contact comparison">
        <summary>Compare subpixel marker and ball models</summary>
        <p>
          Each model changes one kind of input, using the same two originals and the same calibrated contact limits.
        </p>
        <label>
          <input
            type="checkbox"
            checked={reviewClippedWings}
            disabled={busy}
            onChange={(event) => {
              setReviewClippedWings(event.target.checked);
              setSubpixel(undefined);
              setSubpixelError('');
            }}
          />
          Compare unsaturated edges of clipped markers
        </label>
        <button type="button" disabled={busy} onClick={() => void compareSubpixel()}>
          Compare subpixel models
        </button>
        {subpixelError && <p role="alert">{subpixelError}</p>}
        {subpixel && (
          <div role="status">
            <p>Original frames {subpixel.frame_indexes.join(', ')}.</p>
            <SubpixelVariantSummary label="Marker lobe fit" variant={subpixel.comparison.marker_pose} />
            <SubpixelVariantSummary label="Ball rim interpolation" variant={subpixel.comparison.ball_rim} />
            {subpixel.comparison.ball_rim.sampling_density !== undefined && (
              <SamplingDensitySummary
                result={subpixel.comparison.ball_rim.sampling_density}
                indexes={subpixel.frame_indexes}
              />
            )}
            {subpixel.comparison.joint_pose_and_rim && (
              <SubpixelVariantSummary
                label="Marker and rim together"
                variant={subpixel.comparison.joint_pose_and_rim}
              />
            )}
            {reviewClippedWings && subpixel.comparison.clipped_marker_pose && (
              <SubpixelVariantSummary
                label="Marker fit from unsaturated edges"
                variant={subpixel.comparison.clipped_marker_pose}
              />
            )}
            <p>These are software comparisons, not measured error or a change to the saved shot.</p>
          </div>
        )}
      </details>
      <details aria-label="Ball rim stress comparison">
        <summary>Stress the original ball rim</summary>
        <p>
          On an already qualified contact estimate, check what changes if the rim moves by one pixel in or out, or if
          one image quadrant is removed. No missing pixels are filled in.
        </p>
        <button type="button" disabled={busy} onClick={() => void stressBallRim()}>
          Run rim stress checks
        </button>
        {rimStressError && <p role="alert">{rimStressError}</p>}
        {rimStress && (
          <div role="status">
            <p>Original frames {rimStress.frame_indexes.join(', ')}.</p>
            <RimStressResult label="One-pixel rim-size change" group={rimStress.size_shifts} />
            <RimStressResult label="Omit one rim quadrant" group={rimStress.sector_omissions} />
            <p>These are software scenarios, not a physical uncertainty bound or an update to the saved shot.</p>
          </div>
        )}
      </details>
      <button type="button" disabled={busy} onClick={() => void load()}>
        Load last stationary original
      </button>
      {preview && (
        <fieldset className="impact-controls__fields" disabled={busy}>
          <RimFrame
            preview={preview}
            width={width}
            height={height}
            coordinates={selection}
            reviewed={overlay}
            occlusionLabel="amber is your marked foreground"
            disabled={busy}
            onBox={changeBox}
          />
          <label>
            <input
              type="checkbox"
              checked={allowEarlierAddress}
              onChange={(event) => {
                setAllowEarlierAddress(event.target.checked);
                setResult(undefined);
                setError('');
                setSuggestionNote('');
              }}
            />
            Try an earlier stationary block if the nearest originals lack a visible edge
          </label>
          <button type="button" onClick={() => void suggest()}>
            Suggest a foreground box
          </button>
          {suggestionNote && <p>{suggestionNote}</p>}
          <label>
            Visible foreground box X0, Y0, X1, Y1
            <input value={selection} onChange={(event) => changeBox(event.target.value)} />
          </label>
          <label>
            <input
              type="checkbox"
              checked={confirmed}
              disabled={!validBox}
              onChange={(event) => {
                setConfirmed(event.target.checked);
                setResult(undefined);
                setError('');
              }}
            />
            I can see the foreground in this original frame
          </label>
          <button type="button" disabled={!validBox || !confirmed} onClick={() => void review()}>
            Check visible edge without saving
          </button>
        </fieldset>
      )}
      {error && <p role="alert">{error}</p>}
      {result && (
        <p role="status">
          Conditional optical comparison from address frames {result.address_frame_indexes.join(', ')}. No Face Impact
          or sensor timing was established.
        </p>
      )}
    </details>
  );
}
