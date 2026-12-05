import { useId } from 'react';
import type { MetricPoint as Point, MetricShot } from '../utils/realShotMetricHistory';

export function RealShotImpactDiagram({
  outline,
  impact,
  renderedFace = false,
}: {
  outline: Point[];
  impact: MetricShot['impact'];
  renderedFace?: boolean;
}) {
  const material = useId();
  const clip = useId();
  const scale = 45 / Math.max(1, ...outline.flat().map(Math.abs));
  const xy = ([x, y]: Point) => [64 + x * scale, 52 - y * scale];
  const [x, y] = xy([impact.x_mm, impact.y_mm]);
  const [left, top] = xy([impact.x_bounds_mm[0], impact.y_bounds_mm[1]]);
  const [right, bottom] = xy([impact.x_bounds_mm[1], impact.y_bounds_mm[0]]);
  const boundary = outline.map((point) => xy(point).join(',')).join(' ');
  return (
    <svg viewBox="0 0 128 104" width="220" role="img" aria-label="Estimated clubface impact and uncertainty bounds">
      {renderedFace && (
        <defs>
          <linearGradient id={material} x1="0%" y1="0%" x2="65%" y2="100%">
            <stop offset="0%" stopColor="#92a5ad" />
            <stop offset="34%" stopColor="#ecf1f4" />
            <stop offset="67%" stopColor="#a1b0b7" />
            <stop offset="100%" stopColor="#647983" />
          </linearGradient>
          <clipPath id={clip}>
            <polygon points={boundary} />
          </clipPath>
        </defs>
      )}
      <polygon points={boundary} fill={renderedFace ? 'url(#' + material + ')' : 'none'} stroke="currentColor" />
      {renderedFace && (
        <g clipPath={'url(#' + clip + ')'} stroke="#647983" strokeWidth="0.35" opacity="0.6">
          {Array.from({ length: 14 }, (_, i) => (
            <path key={i} d={'M20 ' + (22 + i * 4.5) + 'H108'} />
          ))}
        </g>
      )}
      <line x1="64" y1="52" x2={x} y2={y} stroke="currentColor" strokeDasharray="2 2" />
      <rect x={left} y={top} width={right - left} height={bottom - top} fill="none" stroke="currentColor" />
      <circle cx="64" cy="52" r="1.5" fill="currentColor" />
      <circle cx={x} cy={y} r="2.5" fill="var(--color-accent)" />
    </svg>
  );
}
