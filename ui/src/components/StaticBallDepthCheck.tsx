import { useEffect, useRef, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import { readStaticBallHint, staticBallHintKey, writeStaticBallHint } from '../utils/staticBallSearchHint';

type Point = [number, number];
type Frame = { index: number; sha256: string };
type BallSelection = {
  recording_id: string;
  index: number;
  frame_sha256: string;
  center_hint_xy_px: Point;
  radius_hint_px: number;
};
export type StaticBallPacket = {
  primary: BallSelection;
  secondary: BallSelection;
  same_unmoved_ball_confirmed: true;
  measured_ball_radius_mm: number;
  min_parallax_deg: number;
  max_ray_separation_mm: number;
  max_same_center_delta_mm: number;
};
export type StaticBallResult = {
  parallax_deg: number;
  max_center_delta_mm: number;
  shared_center_rim?: { supported_by_both: boolean };
  physically_validated: false;
  eligible_for_live_impact: false;
  exposure_sync_verified: false;
};

function BallObservation({
  label,
  recordings,
  onChoice,
}: {
  label: string;
  recordings: readonly string[];
  onChoice: (value: BallSelection | null) => void;
}) {
  const [id, setId] = useState('');
  const [index, setIndex] = useState('0');
  const [view, setView] = useState<{ image: string; receipt: Frame; size: Point; hintKey?: string }>();
  const [center, setCenter] = useState<Point | null>(null);
  const [radius, setRadius] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  useEffect(
    () => () => {
      if (view) URL.revokeObjectURL(view.image);
    },
    [view]
  );
  const requestable = id !== '' && index.trim() !== '' && Number.isSafeInteger(Number(index)) && Number(index) >= 0;

  function clear() {
    setView(undefined);
    setCenter(null);
    setRadius(0);
    setError('');
    onChoice(null);
  }

  async function load() {
    if (!requestable || busy) return;
    clear();
    setBusy(true);
    const controller = new AbortController();
    pending.current = controller;
    try {
      const current = Number(index);
      const manifest = await setupRequest('continuous-open', { id }, controller.signal).then((response) =>
        response.json()
      );
      const receipt = manifest?.frames?.find((row: Frame) => row.index === current);
      const width = manifest?.mode?.width;
      const height = manifest?.mode?.height;
      if (
        manifest?.id !== id ||
        manifest.state !== 'complete' ||
        manifest.capture_purpose != null ||
        !/^[0-9a-f]{64}$/.test(receipt?.sha256 ?? '') ||
        !Number.isInteger(width) ||
        !Number.isInteger(height) ||
        width < 80 ||
        height < 80
      )
        throw new Error('The saved frame receipt is unavailable.');
      const image = await setupRequest('continuous-frame', { id, index: current, view: 'raw' }, controller.signal).then(
        (response) => response.blob()
      );
      if (image.type !== 'image/png' || !image.size) throw new Error('The saved frame is not a readable PNG.');
      if (!controller.signal.aborted)
        setView({
          image: URL.createObjectURL(image),
          receipt,
          size: [width, height],
          hintKey: staticBallHintKey(manifest.identity?.opened, manifest.mode),
        });
    } catch (failure) {
      if (!controller.signal.aborted)
        setError(failure instanceof Error ? failure.message : 'The original ball image could not be opened.');
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  const savedHint = view ? readStaticBallHint(view.hintKey, view.size) : undefined;

  function selectRimHint(center: Point, radiusPx: number) {
    if (!view) return;
    setError('');
    setCenter(center);
    setRadius(radiusPx);
    onChoice({
      recording_id: id,
      index: view.receipt.index,
      frame_sha256: view.receipt.sha256,
      center_hint_xy_px: center,
      radius_hint_px: radiusPx,
    });
  }

  return (
    <fieldset disabled={busy} className="static-pair-review__view">
      <legend>{label}</legend>
      <label>
        {label} recording{' '}
        <select
          value={id}
          onChange={(e) => {
            setId(e.target.value);
            clear();
          }}
        >
          <option value="">Select a saved stationary-ball clip</option>
          {recordings.map((recording) => (
            <option key={recording}>{recording}</option>
          ))}
        </select>
      </label>
      <label>
        {label} frame{' '}
        <input
          value={index}
          type="number"
          min={0}
          step={1}
          onChange={(e) => {
            setIndex(e.target.value);
            clear();
          }}
        />
      </label>
      <button type="button" disabled={!requestable} onClick={() => void load()}>
        Open {label.toLowerCase()} frame
      </button>
      {error && <p role="alert">{error}</p>}
      {view && (
        <>
          <p>Click the visible ball center, then its edge. The points only guide the search.</p>
          {savedHint && (
            <button type="button" onClick={() => selectRimHint(savedHint.center, savedHint.radiusPx)}>
              Reuse {label.toLowerCase()} search hint for this camera and mode
            </button>
          )}
          <div style={{ position: 'relative', maxWidth: '36rem' }}>
            <img
              src={view.image}
              alt={label + ' original'}
              style={{ display: 'block', width: '100%' }}
              onClick={(event) => {
                const b = event.currentTarget.getBoundingClientRect();
                const [w, h] = view.size;
                const point: Point = [
                  (w * (event.clientX - b.left)) / b.width,
                  (h * (event.clientY - b.top)) / b.height,
                ];
                if (radius || !center) {
                  setCenter(point);
                  setRadius(0);
                  onChoice(null);
                  return;
                }
                const r = Math.hypot(point[0] - center[0], point[1] - center[1]);
                if (r < 10 || r > Math.min(w, h) / 4) {
                  setError('Choose a visible ball edge at least 10 pixels from its center.');
                  return;
                }
                writeStaticBallHint(view.hintKey, view.size, { center, radiusPx: r });
                selectRimHint(center, r);
              }}
            />
            {center && (
              <svg
                aria-hidden="true"
                viewBox={`0 0 ${view.size.join(' ')}`}
                style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none' }}
              >
                <circle cx={center[0]} cy={center[1]} r={radius || 4} fill="none" stroke="#49eaff" strokeWidth="2" />
              </svg>
            )}
          </div>
        </>
      )}
    </fieldset>
  );
}

export function StaticBallDepthCheck({
  recordings,
  disabled,
  run,
}: {
  recordings: readonly string[];
  disabled: boolean;
  run: (packet: StaticBallPacket) => Promise<StaticBallResult>;
}) {
  const [primary, setPrimary] = useState<BallSelection | null>(null);
  const [secondary, setSecondary] = useState<BallSelection | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [radius, setRadius] = useState('21.335');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<StaticBallResult>();
  const ready =
    primary &&
    secondary &&
    primary.recording_id !== secondary.recording_id &&
    primary.frame_sha256 !== secondary.frame_sha256 &&
    confirmed &&
    Number(radius) > 0 &&
    Number.isFinite(Number(radius));

  function resetResult() {
    setResult(undefined);
    setError('');
  }

  async function review() {
    if (!ready || !primary || !secondary) return;
    resetResult();
    setBusy(true);
    try {
      const value = await run({
        primary,
        secondary,
        same_unmoved_ball_confirmed: true,
        measured_ball_radius_mm: Number(radius),
        min_parallax_deg: 4,
        max_ray_separation_mm: 2,
        max_same_center_delta_mm: 10,
      });
      setResult(value);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The original ball views did not support the check.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details aria-label="Stationary ball depth cross-check">
      <summary>Cross-check stationary ball depth</summary>
      <p>Use separate stationary-ball clips. No cameras are opened and no shared exposure clock is assumed.</p>
      <fieldset disabled={disabled || busy}>
        <legend>Original views of the same stationary ball</legend>
        <div className="static-pair-review__views">
          <BallObservation
            label="Primary ball"
            recordings={recordings}
            onChoice={(value) => {
              setPrimary(value);
              setConfirmed(false);
              resetResult();
            }}
          />
          <BallObservation
            label="Overhead ball"
            recordings={recordings}
            onChoice={(value) => {
              setSecondary(value);
              setConfirmed(false);
              resetResult();
            }}
          />
        </div>
        <label>
          Measured ball radius (mm){' '}
          <input
            type="number"
            min="0.01"
            step="0.001"
            value={radius}
            placeholder="21.335"
            onChange={(e) => {
              setRadius(e.target.value);
              resetResult();
            }}
          />
        </label>
        <label>
          <input
            type="checkbox"
            checked={confirmed}
            disabled={!primary || !secondary}
            onChange={(e) => {
              setConfirmed(e.target.checked);
              resetResult();
            }}
          />
          Same ball stayed still and neither fixed camera moved
        </label>
        <p>
          Review limits: at least 4° parallax, up to 2 mm between the two rays and 10 mm between depth estimates. These
          are screening limits, not accuracy claims. The default 21.335 mm is the nominal physical radius, not an image
          measurement.
        </p>
        <button type="button" disabled={!ready} onClick={() => void review()}>
          {busy ? 'Checking both original images…' : 'Review stationary ball depth'}
        </button>
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {result && (
        <div role="status">
          <p>
            Static review only. Depth proposals differed by at most {result.max_center_delta_mm.toFixed(1)} mm, with{' '}
            {result.parallax_deg.toFixed(1)}° parallax. No timing or physical precision has been verified.
          </p>
          {typeof result.shared_center_rim?.supported_by_both === 'boolean' && (
            <p>
              {result.shared_center_rim.supported_by_both
                ? 'Both original contours support the same proposed centre within the review limit.'
                : 'The proposed common centre is not supported by both original contours.'}
            </p>
          )}
        </div>
      )}
    </details>
  );
}
