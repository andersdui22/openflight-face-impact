import { useEffect, useRef, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

type Point = [number, number];
type Orientation = { origin_px: Point; positive_x_corner_px: Point; positive_y_corner_px: Point };
type Detection = { index: number; frame_sha256: string; image_size: Point; board_choices: Orientation[] };
export type ReviewedGroundBoard = {
  source: {
    id: string;
    index: number;
    frame_sha256: string;
    orientation_choice: number;
    board_surface_offset_mm: number;
    surface_and_target_confirmed: true;
  };
  optics: string;
};

type Review = {
  schema: 'openflight-ground-board-plane-review-v1';
  recording_id: string;
  frame_index: number;
  frame_sha256: string;
  physically_validated: false;
  archived: false;
  fit_rms_px: number;
  held_out_rms_px: number;
  held_out_max_px: number;
};

type Repeatability = {
  schema: 'openflight-ground-board-repeatability-v1';
  recording_id: string;
  frame_indexes: [number, number, number];
  payload_sha256: [string, string, string];
  physically_validated: false;
  archived: false;
  max_target_change_deg: number;
  max_normal_change_deg: number;
  max_plane_shift_mm: number;
  max_held_out_error_px: number;
};

export function RealShotGroundBoardReview({
  recordingId,
  frameIndex,
  frameSha,
  optics,
  onUse,
}: {
  recordingId: string;
  frameIndex: number;
  frameSha?: string;
  optics?: { raw: string } | null;
  onUse?: (board: ReviewedGroundBoard) => void;
}) {
  const [preview, setPreview] = useState<{ detection: Detection; uri: string }>();
  const [orientation, setOrientation] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [height, setHeight] = useState('');
  const [result, setResult] = useState<Review>();
  const [unchanged, setUnchanged] = useState(false);
  const [repeatability, setRepeatability] = useState<Repeatability>();
  const [repeatabilityError, setRepeatabilityError] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const objectUrl = useRef<string | null>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (objectUrl.current) URL.revokeObjectURL(objectUrl.current);
    };
  }, []);
  const selected = orientation === '' ? undefined : preview?.detection.board_choices[Number(orientation)];
  const canReview =
    !!selected && confirmed && height.trim() !== '' && Number.isFinite(Number(height)) && Number(height) >= 0;

  function clearRepeatability() {
    setUnchanged(false);
    setRepeatability(undefined);
    setRepeatabilityError('');
  }

  async function load() {
    if (!optics || !frameSha || busy) return;
    if (objectUrl.current) URL.revokeObjectURL(objectUrl.current);
    setPreview(undefined);
    setResult(undefined);
    clearRepeatability();
    setOrientation('');
    setConfirmed(false);
    setError('');
    setBusy(true);
    try {
      const [detection, png] = await Promise.all([
        setupRequest('multiview-board-annotation', {
          id: recordingId,
          index: frameIndex,
          optics_candidate_json: optics.raw,
        }).then((response) => response.json() as Promise<Detection>),
        setupRequest('continuous-frame', { id: recordingId, index: frameIndex, view: 'raw' }).then((response) =>
          response.blob()
        ),
      ]);
      if (detection.index !== frameIndex || detection.frame_sha256 !== frameSha || !detection.board_choices.length) {
        throw new Error('The board detection does not match the selected original frame.');
      }
      if (mounted.current) {
        objectUrl.current = URL.createObjectURL(png);
        setPreview({ detection, uri: objectUrl.current });
      }
    } catch (failure) {
      if (mounted.current) setError(failure instanceof Error ? failure.message : 'Board detection failed.');
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  async function review() {
    if (!optics || !canReview || busy) return;
    setError('');
    setResult(undefined);
    clearRepeatability();
    setBusy(true);
    try {
      const request = await setupRequest('continuous-ground-board-plane', {
        id: recordingId,
        index: frameIndex,
        frame_sha256: frameSha,
        optics_candidate_json: optics.raw,
        orientation_choice: Number(orientation),
        surface_and_target_confirmed: true,
        board_surface_offset_mm: Number(height),
      });
      const output = (await request.json()) as Review;
      if (
        output.schema !== 'openflight-ground-board-plane-review-v1' ||
        output.recording_id !== recordingId ||
        output.frame_index !== frameIndex ||
        output.frame_sha256 !== frameSha ||
        output.physically_validated !== false ||
        output.archived !== false ||
        ![output.fit_rms_px, output.held_out_rms_px, output.held_out_max_px].every(
          (value) => Number.isFinite(value) && value >= 0
        )
      )
        throw new Error('The result is not a matching non-saving ground plane review.');
      if (mounted.current) setResult(output);
    } catch (failure) {
      if (mounted.current) setError(failure instanceof Error ? failure.message : 'Ground plane review failed.');
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  async function checkRepeatability() {
    if (!optics || !canReview || !unchanged || !result || busy) return;
    setRepeatability(undefined);
    setRepeatabilityError('');
    setBusy(true);
    try {
      const response = await setupRequest('continuous-ground-board-plane', {
        operation: 'repeatability',
        id: recordingId,
        index: frameIndex,
        frame_sha256: frameSha,
        optics_candidate_json: optics.raw,
        orientation_choice: Number(orientation),
        surface_and_target_confirmed: true,
        board_surface_offset_mm: Number(height),
        reference_unchanged_confirmed: true,
      });
      const output = (await response.json()) as Repeatability;
      if (
        output.schema !== 'openflight-ground-board-repeatability-v1' ||
        output.recording_id !== recordingId ||
        output.frame_indexes?.length !== 3 ||
        output.frame_indexes[0] !== frameIndex ||
        output.payload_sha256?.length !== 3 ||
        output.payload_sha256[0] !== frameSha ||
        output.physically_validated !== false ||
        output.archived !== false ||
        ![
          output.max_target_change_deg,
          output.max_normal_change_deg,
          output.max_plane_shift_mm,
          output.max_held_out_error_px,
        ].every((value) => Number.isFinite(value) && value >= 0)
      )
        throw new Error('The repeatability check does not match the reviewed original.');
      if (mounted.current) setRepeatability(output);
    } catch (failure) {
      if (mounted.current)
        setRepeatabilityError(failure instanceof Error ? failure.message : 'Original check views unavailable.');
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  return (
    <details aria-label="Ground plane setup preview">
      <summary>Review the hitting surface with a checkerboard</summary>
      <p>
        Use a saved frame with the checkerboard flat on the hitting surface. The printed board needs a measured height
        above the surface.
      </p>
      {!optics && <p>First select compatible camera optics from a separate recording.</p>}
      <button type="button" disabled={!optics || !frameSha || busy} onClick={() => void load()}>
        Detect the board on frame {frameIndex}
      </button>
      {preview && (
        <>
          <svg
            role="img"
            aria-label="Original board frame with selected physical axes"
            viewBox={`0 0 ${preview.detection.image_size.join(' ')}`}
            width="560"
            style={{ display: 'block', maxWidth: '100%' }}
          >
            <image
              href={preview.uri}
              width={preview.detection.image_size[0]}
              height={preview.detection.image_size[1]}
            />
            {selected && (
              <g strokeWidth="3" fontSize="18" fontWeight="bold">
                <line
                  x1={selected.origin_px[0]}
                  y1={selected.origin_px[1]}
                  x2={selected.positive_x_corner_px[0]}
                  y2={selected.positive_x_corner_px[1]}
                  stroke="#f59e0b"
                />
                <line
                  x1={selected.origin_px[0]}
                  y1={selected.origin_px[1]}
                  x2={selected.positive_y_corner_px[0]}
                  y2={selected.positive_y_corner_px[1]}
                  stroke="#22d3ee"
                />
                <circle cx={selected.origin_px[0]} cy={selected.origin_px[1]} r="4" fill="white" />
                <text x={selected.positive_x_corner_px[0]} y={selected.positive_x_corner_px[1]} fill="#f59e0b">
                  +X target
                </text>
              </g>
            )}
          </svg>
          <div className="impact-controls__fields">
            <label>
              Physical board orientation
              <select
                value={orientation}
                disabled={busy}
                onChange={(event) => {
                  setOrientation(event.target.value);
                  setConfirmed(false);
                  setResult(undefined);
                  clearRepeatability();
                }}
              >
                <option value="">Choose and check the axes</option>
                {preview.detection.board_choices.map((_, index) => (
                  <option key={index} value={index}>
                    Orientation {index + 1}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Printed board height above surface (mm)
              <input
                type="number"
                step="any"
                min="0"
                value={height}
                disabled={busy}
                onChange={(event) => {
                  setHeight(event.target.value);
                  setResult(undefined);
                  clearRepeatability();
                }}
              />
            </label>
            <label>
              <input
                type="checkbox"
                checked={confirmed}
                disabled={!selected || busy}
                onChange={(event) => {
                  setConfirmed(event.target.checked);
                  setResult(undefined);
                  clearRepeatability();
                }}
              />
              I verified that the board is flat, the axes match the physical board, and +X points toward the target.
            </label>
            <button type="button" disabled={!canReview || busy} onClick={() => void review()}>
              Review ground plane without saving
            </button>
          </div>
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {result && (
        <details aria-label="Ground reference repeatability">
          <summary>Check the same board axes on other originals</summary>
          <p>Checks the fitted ground and target direction in two nearby originals without changing this setup.</p>
          <label>
            <input
              type="checkbox"
              disabled={busy}
              checked={unchanged}
              onChange={(event) => {
                setUnchanged(event.target.checked);
                setRepeatability(undefined);
                setRepeatabilityError('');
              }}
            />
            The camera, board and physical target remained unchanged
          </label>
          <button type="button" disabled={!unchanged || busy} onClick={() => void checkRepeatability()}>
            Check ground reference repeatability
          </button>
          {repeatabilityError && <p role="alert">{repeatabilityError}</p>}
          {repeatability && (
            <p role="status">
              Original frames {repeatability.frame_indexes.join(', ')}. Maximum ground-normal change{' '}
              {repeatability.max_normal_change_deg.toFixed(2)}°, target-line change{' '}
              {repeatability.max_target_change_deg.toFixed(2)}°, and plane shift{' '}
              {repeatability.max_plane_shift_mm.toFixed(1)} mm. Repeatability is not a physical accuracy bound.
            </p>
          )}
        </details>
      )}
      {result && (
        <div role="status">
          <p>Conditional ground-plane preview, not saved or physically validated.</p>
          <p>
            Unused corner reprojection: {result.held_out_rms_px.toFixed(2)} px RMS; {result.held_out_max_px.toFixed(2)}{' '}
            px maximum.
          </p>
          <p>
            A separate ball and club sole reference is still required. No ground contact or low point was calculated.
          </p>
          {onUse && optics && frameSha && canReview && (
            <button
              type="button"
              onClick={() =>
                onUse({
                  source: {
                    id: recordingId,
                    index: frameIndex,
                    frame_sha256: frameSha,
                    orientation_choice: Number(orientation),
                    board_surface_offset_mm: Number(height),
                    surface_and_target_confirmed: true,
                  },
                  optics: optics.raw,
                })
              }
            >
              Use reviewed board for stationary ball
            </button>
          )}
        </div>
      )}
    </details>
  );
}
