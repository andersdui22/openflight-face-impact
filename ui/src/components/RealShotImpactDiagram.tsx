import type { MetricPoint as Point, MetricShot } from '../utils/realShotMetricHistory';

export function RealShotImpactDiagram({ outline, impact }: { outline: Point[]; impact: MetricShot['impact'] }) {
  const scale = 45 / Math.max(1, ...outline.flat().map(Math.abs));
  const xy = ([x, y]: Point) => [64 + x * scale, 52 - y * scale];
  const [x, y] = xy([impact.x_mm, impact.y_mm]);
  const [left, top] = xy([impact.x_bounds_mm[0], impact.y_bounds_mm[1]]);
  const [right, bottom] = xy([impact.x_bounds_mm[1], impact.y_bounds_mm[0]]);
  return (
    <svg viewBox="0 0 128 104" width="220" role="img" aria-label="Estimated clubface impact and uncertainty bounds">
      <polygon points={outline.map((point) => xy(point).join(',')).join(' ')} fill="none" stroke="currentColor" />
      <line x1="64" y1="52" x2={x} y2={y} stroke="currentColor" strokeDasharray="2 2" />
      <rect x={left} y={top} width={right - left} height={bottom - top} fill="none" stroke="currentColor" />
      <circle cx="64" cy="52" r="1.5" fill="currentColor" />
      <circle cx={x} cy={y} r="2.5" fill="var(--color-accent)" />
    </svg>
  );
}
