import { useEffect, useState, type MouseEvent } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import './clubCalibrationPreview.css';

type Point = [number, number];
type Candidate = { x: number; y: number; clear: boolean };
type Preview = {
  width: number;
  height: number;
  count: number;
  points: Candidate[];
  jpeg_base64: string;
};

function label(count: number) {
  if (count > 5) return `Too many markers: ${count} candidates`;
  return `${count} marker candidate${count === 1 ? '' : 's'}`;
}

export function ClubCalibrationPreview({
  identity,
  mode,
  threshold,
  savedCount,
  disabled,
  onUse,
}: {
  identity: string;
  mode: Record<string, unknown> & { width: number; height: number };
  threshold: number;
  savedCount?: number;
  disabled: boolean;
  onUse: (points: Point[]) => void;
}) {
  const { width, height } = mode;
  const requestBody = JSON.stringify({ identity, mode, marker_threshold: threshold });
  const [sample, setSample] = useState<Preview>();
  const [error, setError] = useState('');
  const [frozen, setFrozen] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [expected, setExpected] = useState(savedCount === 4 || savedCount === 5 ? String(savedCount) : 'auto');
  const [draft, setDraft] = useState<Point[]>([]);
  const [target, setTarget] = useState<number | null>(null);
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    if (frozen || disabled) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function read() {
      try {
        const response = await setupRequest('live-club-preview', JSON.parse(requestBody) as object, controller.signal);
        const value = (await response.json()) as Preview;
        if (controller.signal.aborted) return;
        if (value.width !== width || value.height !== height) throw new Error('Waiting for the selected camera mode.');
        setSample(value);
        setError('');
      } catch (failure) {
        if (controller.signal.aborted) return;
        setSample(undefined);
        setError(failure instanceof Error ? failure.message : 'Camera preview unavailable.');
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(() => void read(), 650);
      }
    }
    void read();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [frozen, requestBody, width, height, disabled]);

  const marks = frozen ? draft.map(([x, y]) => ({ x, y, clear: true })) : (sample?.points ?? []);
  const correctCount =
    expected === 'auto' ? draft.length === 4 || draft.length === 5 : draft.length === Number(expected);
  const distinct = new Set(draft.map((point) => point.join(','))).size === draft.length;
  function place(event: MouseEvent<SVGSVGElement>) {
    if (!frozen || !editing || disabled || (target === null && draft.length >= 5)) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - rect.left) * width) / rect.width;
    const y = ((event.clientY - rect.top) * height) / rect.height;
    if (!(x >= 0 && x < width && y >= 0 && y < height)) return;
    const point: Point = [Math.round(x * 10) / 10, Math.round(y * 10) / 10];
    if (point[0] >= width || point[1] >= height) return;
    setDraft((old) => (target === null ? [...old, point] : old.map((p, index) => (index === target ? point : p))));
    setTarget(null);
  }

  return (
    <section className="club-calibration-preview" aria-label="Live club calibration">
      <h3>1. See and position the club</h3>
      <p>
        Hold the club steady with the face toward the camera. Numbers on the live image label candidates in this frame,
        not permanent tracking identities.
      </p>
      {!frozen && (
        <p role="status">
          {disabled
            ? 'Preview suspended while a capture or setup operation is active.'
            : sample
              ? label(sample.count)
              : error || 'Waiting for the club camera image…'}
        </p>
      )}
      {sample && (frozen || !disabled) && (
        <>
          <div className="impact-controls__fields">
            <button
              type="button"
              disabled={disabled}
              onClick={() => {
                if (frozen) {
                  setSample(undefined);
                  setFrozen(false);
                  setEditing(false);
                } else {
                  setDraft(sample.points.filter((p) => p.clear).map((p) => [p.x, p.y]));
                  setTarget(null);
                  setFrozen(true);
                }
              }}
            >
              {frozen ? 'Resume live image' : 'Freeze club image'}
            </button>
            <label>
              Marker count for this reference
              <select value={expected} disabled={disabled} onChange={(event) => setExpected(event.target.value)}>
                <option value="auto">Auto (4 or 5)</option>
                <option value="4">4 dots</option>
                <option value="5">5 dots</option>
              </select>
            </label>
            <label>
              Club image zoom
              <select value={zoom} onChange={(event) => setZoom(Number(event.target.value))}>
                <option value={1}>Fit</option>
                <option value={2}>2×</option>
                <option value={3}>3×</option>
              </select>
            </label>
          </div>
          <div className="club-calibration-preview__scroll">
            <div
              className="club-calibration-preview__frame"
              style={{ width: `min(${zoom * 100}%, ${(44 * width * zoom) / height}vh)` }}
            >
              <img
                src={`data:image/jpeg;base64,${sample.jpeg_base64}`}
                width={width}
                height={height}
                alt="Current club camera frame"
                draggable={false}
              />
              <svg
                viewBox={`0 0 ${width} ${height}`}
                preserveAspectRatio="none"
                aria-label="Numbered marker candidates"
                role="img"
                onClick={place}
                className={editing && frozen && !disabled ? 'club-calibration-preview__edit' : undefined}
              >
                {marks.map(({ x, y, clear }, index) => (
                  <g key={index} data-marker={index + 1}>
                    <circle
                      cx={x}
                      cy={y}
                      r={8}
                      fill="none"
                      stroke={target === index || !clear ? '#fbbf24' : '#2dd4bf'}
                      strokeWidth={2}
                    />
                    <text x={Math.min(width - 13, x + 10)} y={Math.max(14, y - 5)}>
                      {index + 1}
                    </text>
                  </g>
                ))}
              </svg>
            </div>
          </div>
          {frozen && (
            <>
              <p role="status">
                Frozen image: {label(sample.count)}. Draft: {draft.length} selected.
              </p>
              <p>
                Use a clearly visible dot only. To move a point, select its number and then click the dot in the image.
                Remove false reflections or clear the draft and click the dots in your chosen order.
              </p>
              <div className="impact-controls__fields">
                <button
                  type="button"
                  disabled={disabled || draft.length >= 5}
                  onClick={() => {
                    setTarget(null);
                    setEditing(true);
                  }}
                >
                  Add next dot
                </button>
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => {
                    setDraft([]);
                    setTarget(null);
                    setEditing(true);
                  }}
                >
                  Clear draft points
                </button>
                {draft.map((_, index) => (
                  <div key={index}>
                    <button
                      type="button"
                      disabled={disabled}
                      aria-pressed={target === index}
                      onClick={() => {
                        setTarget(index);
                        setEditing(true);
                      }}
                    >
                      Move {index + 1}
                    </button>
                    <button
                      type="button"
                      disabled={disabled}
                      onClick={() => {
                        setDraft((old) => old.filter((_, n) => n !== index));
                        setTarget(null);
                      }}
                    >
                      Remove {index + 1}
                    </button>
                  </div>
                ))}
              </div>
              <button type="button" disabled={disabled || !correctCount || !distinct} onClick={() => onUse(draft)}>
                Use reviewed points in club draft
              </button>
              {expected !== 'auto' && !correctCount && <p>Select exactly {expected} clearly visible dots.</p>}
              <a href={`data:image/jpeg;base64,${sample.jpeg_base64}`} download="openflight-club-reference.jpg">
                Download this frozen reference image
              </a>
              <p>
                A reviewed preview image supplies a 2D reference only. It is not raw camera data or a metric
                calibration.
              </p>
            </>
          )}
        </>
      )}
    </section>
  );
}
