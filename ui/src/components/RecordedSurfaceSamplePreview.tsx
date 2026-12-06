import type { SurfacePreview } from '../utils/recordedSurfacePreview';

export function RecordedSurfaceSamplePreview({ data }: { data: SurfacePreview }) {
  const x = data.outline_xy.map((point) => point[0]);
  const y = data.outline_xy.map((point) => -point[1]);
  const left = Math.min(...x);
  const top = Math.min(...y);
  const width = Math.max(...x) - left;
  const height = Math.max(...y) - top;
  if (width <= 0 || height <= 0) return null;
  const pad = Math.max(width, height) * 0.1;
  const radius = pad * 0.25;
  const stroke = radius * 0.45;
  return (
    <figure>
      <svg
        aria-label="Observed surface sample preview"
        role="img"
        viewBox={`${left - pad} ${top - pad} ${width + 2 * pad} ${height + 2 * pad}`}
        style={{ display: 'block', width: '100%', maxWidth: '24rem' }}
      >
        <polygon
          points={data.outline_xy.map(([u, v]) => `${u},${-v}`).join(' ')}
          stroke="#91abd2"
          strokeWidth={stroke}
          fill="#91abd2"
          fillOpacity=".15"
        />
        {data.fit_xy.map(([u, v], i) => (
          <circle key={i} cx={u} cy={-v} r={radius} fill="#2389b3" />
        ))}
        {data.check_xy.map(([u, v], i) => (
          <circle key={i} cx={u} cy={-v} r={radius} stroke="#b36123" strokeWidth={stroke} fill="none" />
        ))}
        <path d={`M${-radius},0 H${radius} M0,${-radius} V${radius}`} stroke="currentColor" strokeWidth={stroke} />
      </svg>
      <figcaption>
        Sampled outline only. Blue: surface fit points. Gold rings: separate physical check points. Cross: marked
        reference centre, not a verified sweet spot.
      </figcaption>
    </figure>
  );
}
