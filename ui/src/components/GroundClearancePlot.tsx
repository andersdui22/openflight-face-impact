import type { GroundClearanceSample } from '../utils/groundClearanceSamples';

type Estimate = { offset: number; height: number; title: string; color: string };

export function GroundClearancePlot({
  samples,
  contact,
  low,
}: {
  samples: GroundClearanceSample[];
  contact: number | null;
  low: { offset: number; frame: number | null } | null;
}) {
  const horizontal = samples.flatMap((row) => [row.ball_relative_min_mm, row.ball_relative_max_mm]);
  const lowSample = samples.find((row) => row.frame_index === low?.frame);
  const points: Estimate[] = [];
  if (contact != null) points.push({ offset: contact, height: 0, title: 'Estimated first crossing', color: '#117062' });
  if (low && lowSample)
    points.push({
      offset: low.offset,
      height: lowSample.clearance_mm,
      title: 'Lowest sampled position',
      color: '#075985',
    });
  horizontal.push(...points.map((point) => point.offset));
  const vertical = samples.map((row) => row.clearance_mm);
  const xStart = Math.min(-5, ...horizontal);
  const xEnd = Math.max(5, ...horizontal);
  const yStart = Math.min(-4, ...vertical);
  const yEnd = Math.max(4, ...vertical);
  const left = 64;
  const right = 594;
  const top = 45;
  const bottom = 199;
  const px = (value: number) => left + ((value - xStart) / (xEnd - xStart)) * (right - left);
  const py = (value: number) => bottom - ((value - yStart) / (yEnd - yStart)) * (bottom - top);
  const ground = py(0);
  const ball = px(0);

  return (
    <figure style={{ marginInline: 0, maxWidth: '47rem' }}>
      <svg
        role="img"
        aria-label="Sampled sole height around the stationary ball reference"
        viewBox="0 0 640 256"
        style={{ display: 'block', width: '100%', background: '#edf4f2', borderRadius: '8px' }}
      >
        <rect x={left - 8} y={ground} width={right - left + 16} height={bottom - ground + 8} fill="#e1e9e5" />
        <line x1={left - 8} x2={right + 8} y1={ground} y2={ground} stroke="#475569" strokeWidth="1.5" />
        <line x1={ball} x2={ball} y1={top - 9} y2={bottom + 8} stroke="#64748b" strokeDasharray="4 4" />
        <g fill="#334155" fontSize="13">
          <text x="15" y="23">
            Sole clearance (mm)
          </text>
          <text x={ball} y={top - 12} textAnchor="middle">
            Ball reference
          </text>
          <text x={left - 13} y={top + 3} textAnchor="end">
            {yEnd.toFixed(1)}
          </text>
          <text x={left - 13} y={ground + 4} textAnchor="end">
            0
          </text>
          <text x={left - 13} y={bottom + 3} textAnchor="end">
            {yStart.toFixed(1)}
          </text>
          <text x={left} y="226" textAnchor="middle">
            {xStart.toFixed(1)}
          </text>
          <text x={ball} y="226" textAnchor="middle">
            0
          </text>
          <text x={right} y="226" textAnchor="middle">
            {xEnd.toFixed(1)}
          </text>
          <text x="320" y="246" textAnchor="middle">
            Distance before / after ball (mm)
          </text>
        </g>
        {samples.map((sample) => {
          const leftX = px(sample.ball_relative_min_mm);
          const rightX = px(sample.ball_relative_max_mm);
          const y = py(sample.clearance_mm);
          const title = `Frame ${sample.frame_index}: ${sample.clearance_mm.toFixed(1)} mm clearance, ${sample.ball_relative_min_mm.toFixed(1)} to ${sample.ball_relative_max_mm.toFixed(1)} mm from ball`;
          return (
            <g key={sample.frame_index} data-frame={sample.frame_index} fill="#52667c" stroke="#52667c">
              <title>{title}</title>
              {Math.abs(rightX - leftX) < 1 ? (
                <circle cx={leftX} cy={y} r="3" />
              ) : (
                <line x1={leftX} x2={rightX} y1={y} y2={y} strokeWidth="4" strokeLinecap="round" />
              )}
            </g>
          );
        })}
        {points.map((point) => (
          <circle key={point.title} cx={px(point.offset)} cy={py(point.height)} r="6" fill={point.color} stroke="#fff">
            <title>{point.title}</title>
          </circle>
        ))}
      </svg>
      <figcaption>
        {points.length > 0 && (
          <ul
            aria-label="Ground model plot markers"
            style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', padding: 0, listStyle: 'none' }}
          >
            {points.map((point) => (
              <li key={point.title}>
                <span aria-hidden="true" style={{ color: point.color }}>
                  ●{' '}
                </span>
                {point.title}
              </li>
            ))}
          </ul>
        )}
        One model sample per supported frame. A short bar shows equally low sole points at different positions. No path
        is inferred between samples; negative clearance is model penetration, not observed ground contact.
      </figcaption>
    </figure>
  );
}
