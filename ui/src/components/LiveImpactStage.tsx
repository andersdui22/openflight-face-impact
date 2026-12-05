import { useEffect, useId, useMemo, useRef, type ReactNode } from 'react';
import { impactClubAsset, type ImpactClubArtFamily } from '../utils/impactClubArt';
import type { LiveImpact } from './RealShotLiveImpact';
import type { MetricPoint as Point } from '../utils/realShotMetricHistory';

export type LivePlotView = 'latest' | 'points' | 'heatmap';
export type LiveStageCohort = {
  count: number;
  points: Point[];
  truncated: boolean;
  heatmap: { origin_xy_mm: Point; cell_size_xy_mm: Point; counts_low_to_high_y: number[][] };
};
const settings: { id: LivePlotView; label: string }[] = [
  { id: 'latest', label: 'Latest shot' },
  { id: 'points', label: 'All strikes' },
  { id: 'heatmap', label: 'Heatmap' },
];

// Display landmarks for the original decorative bitmap, not measurement geometry.
const artFace: Record<ImpactClubArtFamily, [number, number, number, number]> = {
  iron: [375, 330, 440, 175],
  driver: [407, 325, 466, 206],
  'fairway-wood': [395, 325, 436, 171],
  hybrid: [390, 326, 403, 170],
  wedge: [366, 319, 420, 188],
};
const VIEW_WIDTH = 751;
const MIRROR = 2 * 63 + VIEW_WIDTH;
const palette = [
  [0, 0, 0, 0, 0],
  [0.01, 17, 146, 86, 62],
  [0.05, 32, 195, 91, 174],
  [0.15, 236, 218, 41, 204],
  [0.25, 243, 132, 26, 219],
  [0.35, 214, 39, 38, 229],
];

function heatRaster(counts: number[][]) {
  if (typeof document === 'undefined' || !counts.length || !counts[0].length) return '';
  const rows = counts.length;
  const cols = counts[0].length;
  const canvas = document.createElement('canvas');
  canvas.width = 96;
  canvas.height = 72;
  const context = canvas.getContext('2d');
  if (!context) return '';
  const rgba = context.createImageData(canvas.width, canvas.height);
  const populated = counts.flatMap((row, y) => row.flatMap((n, x) => (n > 0 ? [{ x, y, n }] : [])));
  if (!populated.length) return '';
  const density = new Float32Array(canvas.width * canvas.height);
  const total = populated.reduce((sum, { n }) => sum + n, 0);
  for (let i = 0; i < density.length; i++) {
    const x = ((i % canvas.width) / (canvas.width - 1)) * cols - 0.5;
    const y = (1 - Math.floor(i / canvas.width) / (canvas.height - 1)) * rows - 0.5;
    density[i] = populated.reduce(
      (weight, point) => weight + point.n * Math.exp(-((point.x - x) ** 2 + (point.y - y) ** 2) / 1.18),
      0
    );
  }
  // Use share of the filtered session, not that session's peak. A new
  // session with a single tight cluster must not rescale another session.
  density.forEach((value, i) => {
    const z = Math.min(0.35, value / total);
    const high = palette.findIndex(([stop]) => stop >= z);
    if (high < 1) return;
    const t = (z - palette[high - 1][0]) / (palette[high][0] - palette[high - 1][0]);
    for (let channel = 1; channel <= 4; channel++) {
      rgba.data[i * 4 + channel - 1] = palette[high - 1][channel] * (1 - t) + palette[high][channel] * t;
    }
  });
  context.putImageData(rgba, 0, 0);
  return canvas.toDataURL();
}

function validInterval(range: unknown, center: number): range is Point {
  return (
    Array.isArray(range) &&
    range.length === 2 &&
    range.every(Number.isFinite) &&
    range[0] <= center &&
    center <= range[1]
  );
}

function rangeText([minimum, maximum]: Point, signed: boolean) {
  const format = (value: number) => `${signed && value > 0 ? '+' : ''}${value.toFixed(1)}`;
  // Round outward rather than presenting a narrower range than the model gave.
  return `${format(Math.floor(minimum * 10) / 10)} to ${format(Math.ceil(maximum * 10) / 10)} mm`;
}

function validStageImpact(result?: LiveImpact | null): result is LiveImpact {
  const values = result?.impact;
  return !!(
    result?.status === 'calibrated_input_estimate' &&
    result.physically_validated === false &&
    result.sensor_contact_time_known === false &&
    Array.isArray(result.outline_xy_mm) &&
    result.outline_xy_mm.length >= 3 &&
    result.outline_xy_mm.length <= 32 &&
    result.outline_xy_mm.every((pair) => Array.isArray(pair) && pair.length === 2 && pair.every(Number.isFinite)) &&
    Math.max(...result.outline_xy_mm.map(([x]) => x)) > 0 &&
    Math.max(...result.outline_xy_mm.map(([, y]) => y)) > 0 &&
    Math.min(...result.outline_xy_mm.map(([x]) => x)) < 0 &&
    Math.min(...result.outline_xy_mm.map(([, y]) => y)) < 0 &&
    values &&
    [values.x_mm, values.y_mm, values.radial_mm].every(Number.isFinite) &&
    values.radial_mm >= 0 &&
    validInterval(values.x_bounds_mm, values.x_mm) &&
    validInterval(values.y_bounds_mm, values.y_mm)
  );
}

export function LiveImpactStage({
  family,
  clubLabel,
  handedness = 'right',
  latest,
  hasSavedShot = false,
  earlierImpact = false,
  latestWithheldReason,
  view,
  setView,
  cohort,
  cohortStatus,
  controls,
  playerControl,
  runReadiness,
  strikeControl,
  selectedStrikeIndex = -1,
  shotCount,
  supportedImpactCount,
}: {
  family?: string;
  clubLabel: string;
  handedness?: 'left' | 'right';
  latest?: LiveImpact;
  hasSavedShot?: boolean;
  earlierImpact?: boolean;
  latestWithheldReason?: string | null;
  view: LivePlotView;
  setView: (mode: LivePlotView) => void;
  cohort?: LiveStageCohort;
  cohortStatus?: string;
  controls?: ReactNode;
  playerControl?: ReactNode;
  runReadiness?: ReactNode;
  strikeControl?: ReactNode;
  selectedStrikeIndex?: number;
  shotCount: number;
  supportedImpactCount?: number;
}) {
  const surface = useRef<HTMLElement>(null);
  const toolbar = useRef<HTMLDivElement>(null);
  const caption = useRef<HTMLElement>(null);
  const metrics = useRef<HTMLDListElement>(null);
  useEffect(() => {
    const stage = surface.current;
    const container = stage?.closest('.impact-desktop__content');
    const parts = [toolbar.current, caption.current, metrics.current];
    if (!stage || !container || !parts.every((part) => part !== null) || !window.ResizeObserver) return;
    const size = () => {
      if (!stage.getClientRects().length) return;
      const available =
        container.getBoundingClientRect().bottom - stage.getBoundingClientRect().top - container.scrollTop;
      const controls = parts.reduce((total, part) => total + (part?.getBoundingClientRect().height ?? 0), 2);
      stage.style.setProperty('--live-stage-art-height', `${Math.max(0, Math.floor(available - controls))}px`);
    };
    const observer = new ResizeObserver(size);
    observer.observe(container);
    for (const part of parts) if (part) observer.observe(part);
    size();
    return () => observer.disconnect();
  }, []);
  const asset = impactClubAsset(family);
  const clip = useId();
  const valid = validStageImpact(latest) ? latest : undefined;
  const impact = valid?.impact;
  const radiusRange =
    impact && validInterval(impact.radial_bounds_mm, impact.radial_mm) && impact.radial_bounds_mm[0] >= 0
      ? impact.radial_bounds_mm
      : undefined;
  const outline = valid?.outline_xy_mm;
  const [artX, centerY, maxWidth, maxHeight] = artFace[asset.kind];
  const leftHand = handedness === 'left';
  const centerX = leftHand ? MIRROR - artX : artX;
  const direction = leftHand ? 1 : -1;
  const maxX = outline ? Math.max(...outline.map(([x]) => Math.abs(x))) : 1;
  const maxY = outline ? Math.max(...outline.map(([, y]) => Math.abs(y))) : 1;
  const unit = Math.min(maxWidth / maxX, maxHeight / maxY) / 2;
  const project = ([x, y]: Point): Point => [centerX + direction * x * unit, centerY - y * unit];
  const boundary = outline?.map((row) => project(row).join(',')).join(' ');
  const [spotX, spotY] = impact ? project([impact.x_mm, impact.y_mm]) : [0, 0];
  const bounds = impact
    ? [project([impact.x_bounds_mm[0], impact.y_bounds_mm[1]]), project([impact.x_bounds_mm[1], impact.y_bounds_mm[0]])]
    : undefined;
  const counts = view === 'heatmap' ? cohort?.heatmap.counts_low_to_high_y : undefined;
  const raster = useMemo(() => (counts ? heatRaster(counts) : ''), [counts]);
  const heatOrigin = cohort?.heatmap.origin_xy_mm;
  const heatCell = cohort?.heatmap.cell_size_xy_mm;
  const heatTop =
    heatOrigin && heatCell && counts
      ? project([heatOrigin[0], heatOrigin[1] + heatCell[1] * counts.length])
      : undefined;
  const metric = (n: number | undefined) => (n === undefined ? '—' : `${Math.abs(n).toFixed(1)} mm`);
  const ticks = (extent: number) =>
    Array.from({ length: 11 }, (_, i) => 10 * (i - 5)).filter((v) => v && Math.abs(v) <= extent);
  return (
    <section ref={surface} className="live-stage" aria-label="Latest Face Impact">
      <div ref={toolbar} className="live-stage__toolbar">
        <div className="live-stage__identity">
          <span>{clubLabel}</span>
          {playerControl}
          <span aria-label="Registered shots">{shotCount} saved</span>
          {supportedImpactCount !== undefined && (
            <span aria-label="Supported impact estimates">{supportedImpactCount} impact estimates</span>
          )}
        </div>
        {controls}
        <div className="live-stage__tabs" role="group" aria-label="Strike display">
          {settings.map(({ id, label }) => (
            <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}>
              {label}
            </button>
          ))}
        </div>
      </div>
      <figure className="live-stage__figure">
        <svg
          className="live-stage__surface"
          viewBox="63 103 751 370"
          role="img"
          aria-label="Clubface impact display"
          data-club-art-family={asset.kind}
          data-artwork-side={handedness}
        >
          <image
            href={asset.url}
            width="864"
            height="576"
            transform={leftHand ? `translate(${MIRROR}) scale(-1 1)` : undefined}
          />
          {boundary && (
            <defs>
              <clipPath id={clip}>
                <polygon points={boundary} />
              </clipPath>
            </defs>
          )}
          {boundary && raster && heatTop && heatCell && counts && (
            <g clipPath={`url(#${clip})`} data-testid="live-density">
              <image
                href={raster}
                x={heatTop[0] * direction}
                y={heatTop[1]}
                width={heatCell[0] * counts[0].length * unit}
                height={heatCell[1] * counts.length * unit}
                preserveAspectRatio="none"
                transform={`scale(${direction} 1)`}
              />
            </g>
          )}
          <g className="live-stage__grid">
            <line x1={centerX - maxWidth / 2 - 18} y1={centerY} x2={centerX + maxWidth / 2 + 18} y2={centerY} />
            <line x1={centerX} y1={centerY - maxHeight / 2 - 24} x2={centerX} y2={centerY + maxHeight / 2 + 24} />
          </g>
          {boundary && (
            <>
              <polygon className="live-stage__outline" points={boundary} />
              <g className="live-stage__ticks">
                {ticks(maxX).map((tick) => (
                  <text key={tick} x={project([tick, 0])[0]} y={centerY + 13} textAnchor="middle">
                    {tick}
                  </text>
                ))}
                {ticks(maxY).map((tick) => (
                  <text key={tick} x={centerX + 8} y={project([0, tick])[1] + 4}>
                    {tick}
                  </text>
                ))}
              </g>
            </>
          )}
          <circle className="live-stage__origin" cx={centerX} cy={centerY} r="3" />
          {boundary && view === 'points' && (
            <g clipPath={`url(#${clip})`} data-testid="live-strike-cloud">
              {cohort?.points.map((point, index) => {
                const [x, y] = project(point);
                return (
                  <circle
                    className="live-stage__point"
                    key={index}
                    cx={x}
                    cy={y}
                    data-selected-strike={index === selectedStrikeIndex ? 'true' : undefined}
                    r={index === selectedStrikeIndex ? 7 : 4.3}
                  />
                );
              })}
            </g>
          )}
          {boundary && view === 'latest' && bounds && (
            <g clipPath={`url(#${clip})`} data-testid="live-latest-spot">
              <rect
                className="live-stage__sensitivity"
                x={Math.min(bounds[0][0], bounds[1][0])}
                y={bounds[0][1]}
                width={Math.abs(bounds[0][0] - bounds[1][0])}
                height={bounds[1][1] - bounds[0][1]}
              />
              <circle className="live-stage__point" cx={spotX} cy={spotY} r="6" />
            </g>
          )}
        </svg>
        <figcaption ref={caption} className="live-stage__caption">
          {runReadiness}
          {strikeControl}
          {valid
            ? 'Calibrated-input estimate in face-plane coordinates. Not physically validated.'
            : hasSavedShot
              ? 'Shot saved without a supported impact point. Club illustration only.'
              : 'No measured impacts yet. Club illustration only.'}
          {earlierImpact && <span>Showing the previous eligible impact, not the latest registered shot.</span>}
          {latestWithheldReason && (
            <span aria-label="Latest shot withholding reason">Latest shot: {latestWithheldReason}</span>
          )}
          {view === 'latest' && impact && (
            <span aria-label="Model sensitivity range">
              Box: X {rangeText(impact.x_bounds_mm, true)} · Y {rangeText(impact.y_bounds_mm, true)}
              {radiusRange && ` · From center ${rangeText(radiusRange, false)}`}. Not a physical uncertainty bound.
            </span>
          )}
          {view === 'heatmap' && raster && (
            <span className="live-stage__legend">Fixed scale · lower to higher share of the session</span>
          )}
          {view !== 'latest' && !cohort && cohortStatus && <span>{cohortStatus}</span>}
          {view === 'points' && cohort?.truncated && (
            <span>
              Showing {cohort.points.length} newest estimates of {cohort.count}.
            </span>
          )}
        </figcaption>
      </figure>
      <dl ref={metrics} className="live-stage__metrics" aria-label="Latest strike offsets">
        <div>
          <dt>{!impact || !impact.x_mm ? 'Heel / toe' : impact.x_mm > 0 ? 'Toward toe' : 'Toward heel'}</dt>
          <dd>{metric(impact?.x_mm)}</dd>
        </div>
        <div>
          <dt>{!impact || !impact.y_mm ? 'Above / below' : impact.y_mm > 0 ? 'Above center' : 'Below center'}</dt>
          <dd>{metric(impact?.y_mm)}</dd>
        </div>
        <div>
          <dt>From center</dt>
          <dd>{metric(impact?.radial_mm)}</dd>
        </div>
      </dl>
    </section>
  );
}
