import { useEffect, useRef, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { ReviewedGroundBoard } from './RealShotGroundBoardReview';
import './RealShotGroundAddressReview.css';

type Point = [number, number];
type AddressRecording = { id: string; frames: { sha256?: string }[]; mode: { width: number; height: number } };
type Result = {
  schema: 'openflight-ground-stationary-address-review-v1';
  recording_id: string;
  frame_indexes: number[];
  frame_sha256: string[];
  board_recording_id: string;
  board_frame_sha256: string;
  center_disagreement_mm: number;
  max_angular_residual_rad: number;
  archived: false;
  physically_validated: false;
};
export type GroundAddressInput = {
  id: string;
  frame_indexes: number[];
  frame_sha256: string[];
  center_hint_xy_px: Point;
  stationary_radius_hint_px: number;
  measured_ball_radius_mm: number;
  max_center_disagreement_mm: number;
  max_plane_penetration_mm: number;
  near_ball_mm: number;
  stationary_ball_confirmed: true;
  unchanged_fixed_camera_confirmed: true;
};

const hash = (value: string | undefined): value is string => !!value && /^[a-f0-9]{64}$/.test(value);

export function RealShotGroundAddressReview({
  board,
  recording,
  frameIndex,
  onClearBoard,
  onUse,
}: {
  board: ReviewedGroundBoard;
  recording: AddressRecording;
  frameIndex: number;
  onClearBoard: () => void;
  onUse?: (address: GroundAddressInput) => void;
}) {
  const [preview, setPreview] = useState<string[]>();
  const [center, setCenter] = useState<Point>();
  const [radius, setRadius] = useState<number>();
  const [spacing, setSpacing] = useState(1);
  const [diameter, setDiameter] = useState('');
  const [stationary, setStationary] = useState(false);
  const [fixed, setFixed] = useState(false);
  const [result, setResult] = useState<Result & { input: GroundAddressInput }>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const loader = useRef<AbortController | null>(null);
  const objectUrls = useRef<string[]>([]);
  const { width, height } = recording.mode;
  const indexes = [frameIndex - spacing, frameIndex, frameIndex + spacing];
  const hashes = indexes.map((index) => recording.frames[index]?.sha256);
  const distinct = hashes.every(hash) && new Set(hashes).size === 3 && !hashes.includes(board.source.frame_sha256);
  const diameterMm = Number(diameter);
  const radiusMm = diameterMm / 2;

  useEffect(
    () => () => {
      loader.current?.abort();
      objectUrls.current.forEach((url) => URL.revokeObjectURL(url));
    },
    []
  );

  function newInput() {
    setResult(undefined);
    setError('');
  }

  async function load() {
    if (busy || !distinct) return;
    setBusy(true);
    newInput();
    const controller = new AbortController();
    loader.current = controller;
    try {
      const images = await Promise.all(
        indexes.map(async (index) => {
          const response = await setupRequest(
            'continuous-frame',
            { id: recording.id, index, view: 'raw' },
            controller.signal
          );
          return response.blob();
        })
      );
      if (controller.signal.aborted) return;
      objectUrls.current.forEach((url) => URL.revokeObjectURL(url));
      objectUrls.current = images.map((image) => URL.createObjectURL(image));
      setPreview(objectUrls.current);
      setStationary(false);
      setCenter(undefined);
      setRadius(undefined);
    } catch (failure) {
      if (!controller.signal.aborted)
        setError(failure instanceof Error ? failure.message : 'Original image unavailable.');
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function mark(element: SVGSVGElement, x: number, y: number) {
    if (busy) return;
    const transform = element.getScreenCTM();
    if (!transform) return;
    const point = new DOMPoint(x, y).matrixTransform(transform.inverse());
    if (point.x < 0 || point.x >= width || point.y < 0 || point.y >= height) return;
    newInput();
    if (!center || radius !== undefined) {
      setCenter([point.x, point.y]);
      setRadius(undefined);
      return;
    }
    const distance = Math.hypot(point.x - center[0], point.y - center[1]);
    if (distance > 0) setRadius(distance);
  }

  async function review() {
    if (
      busy ||
      !preview ||
      !distinct ||
      !stationary ||
      !fixed ||
      !center ||
      !radius ||
      !Number.isFinite(radiusMm) ||
      radiusMm <= 0
    )
      return;
    setBusy(true);
    newInput();
    const controller = new AbortController();
    loader.current = controller;
    try {
      const input: GroundAddressInput = {
        id: recording.id,
        frame_indexes: indexes,
        frame_sha256: hashes.filter(hash),
        center_hint_xy_px: center,
        stationary_radius_hint_px: radius,
        measured_ball_radius_mm: radiusMm,
        max_center_disagreement_mm: 4,
        max_plane_penetration_mm: 2,
        near_ball_mm: 1,
        stationary_ball_confirmed: true,
        unchanged_fixed_camera_confirmed: true,
      };
      const response = await setupRequest(
        'continuous-ground-address-review',
        { board: board.source, optics_candidate_json: board.optics, address: input },
        controller.signal
      );
      const value = (await response.json()) as Result;
      if (controller.signal.aborted) return;
      if (
        value?.schema !== 'openflight-ground-stationary-address-review-v1' ||
        value.recording_id !== recording.id ||
        value.board_recording_id !== board.source.id ||
        value.board_frame_sha256 !== board.source.frame_sha256 ||
        value.archived !== false ||
        value.physically_validated !== false ||
        JSON.stringify(value.frame_indexes) !== JSON.stringify(indexes) ||
        JSON.stringify(value.frame_sha256) !== JSON.stringify(hashes) ||
        ![value.center_disagreement_mm, value.max_angular_residual_rad].every((v) => Number.isFinite(v) && v >= 0)
      ) {
        throw new Error('Review did not match the selected original board and ball frames.');
      }
      setResult({ ...value, input });
    } catch (failure) {
      if (!controller.signal.aborted)
        setError(failure instanceof Error ? failure.message : 'Stationary ball review failed.');
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <details aria-label="Ground stationary ball review">
      <summary>Review the stationary ball for Ground Impact</summary>
      <p>
        Board frame {board.source.index} is selected for this run. Keep the camera and its settings fixed between board
        and ball.
      </p>
      <button type="button" onClick={onClearBoard}>
        Clear selected board
      </button>{' '}
      <label>
        Frame spacing
        <select
          value={spacing}
          disabled={busy}
          onChange={(event) => {
            setSpacing(Number(event.target.value));
            objectUrls.current.forEach((url) => URL.revokeObjectURL(url));
            objectUrls.current = [];
            setPreview(undefined);
            setStationary(false);
            newInput();
          }}
        >
          {[1, 2, 4, 8].map((step) => (
            <option value={step} key={step}>
              {step}
            </option>
          ))}
        </select>
      </label>{' '}
      <button type="button" onClick={() => void load()} disabled={busy || !distinct}>
        Load original ball frames
      </button>
      <p>
        {distinct
          ? `Selected originals: ${indexes.join(', ')}.`
          : 'Select three distinct originals away from the recording edges. Change frame spacing if images repeat.'}
      </p>
      {preview && (
        <>
          <p>On the original image, select the ball centre and then its outer edge. This only sets the search area.</p>
          <div className="ground-address__previews">
            <svg
              role="img"
              aria-label="Original stationary ball frame"
              viewBox={`0 0 ${width} ${height}`}
              className="ground-address__original"
              onClick={(event) => mark(event.currentTarget, event.clientX, event.clientY)}
            >
              <image href={preview[1]} width={width} height={height} />
              {center && (
                <g stroke="#ffce56" fill="none" strokeWidth="1.5">
                  <circle cx={center[0]} cy={center[1]} r={radius ?? 2} />
                  <path d={`M${center[0] - 4},${center[1]}h8m-4,-4v8`} />
                </g>
              )}
            </svg>
            <div className="ground-address__support">
              {[0, 2].map((position) => (
                <figure key={position}>
                  <img src={preview[position]} alt={`Original stationary-ball frame ${indexes[position]}`} />
                  <figcaption>Frame {indexes[position]}</figcaption>
                </figure>
              ))}
            </div>
          </div>
          <fieldset disabled={busy} className="impact-controls__fields">
            <legend>Confirm the measured ball and fixed setup</legend>
            <label>
              Measured ball diameter (mm)
              <input
                type="number"
                step="any"
                min="0"
                value={diameter}
                onChange={(event) => {
                  setDiameter(event.target.value);
                  newInput();
                }}
              />
            </label>
            <label>
              <input
                type="checkbox"
                checked={stationary}
                onChange={(event) => {
                  setStationary(event.target.checked);
                  newInput();
                }}
              />
              I checked that the ball was stationary in all selected frames.
            </label>
            <label>
              <input
                type="checkbox"
                checked={fixed}
                onChange={(event) => {
                  setFixed(event.target.checked);
                  newInput();
                }}
              />
              The camera position and optics were unchanged since the board review.
            </label>
          </fieldset>
          <button
            type="button"
            disabled={busy || !distinct || !center || !radius || !(radiusMm > 0) || !stationary || !fixed}
            onClick={() => void review()}
          >
            {busy ? 'Reviewing originals…' : 'Review stationary ball without saving'}
          </button>
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {result && (
        <div role="status">
          <p>Conditional stationary-ball reference checked on frames {result.frame_indexes.join(', ')}.</p>
          <p>
            Largest centre difference between fitted images: {result.center_disagreement_mm.toFixed(2)} mm. This is not
            a physical accuracy claim.
          </p>
          <p>Not saved. This does not calculate ground contact or low point.</p>
          {onUse && (
            <button type="button" onClick={() => onUse(result.input)}>
              Use reviewed ball for Ground replay
            </button>
          )}
        </div>
      )}
    </details>
  );
}
