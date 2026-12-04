import { useState } from 'react';
import { comparableSessionSummaries, metricHeatCells, type MetricShot } from '../utils/realShotMetricHistory';

export function RealShotHistoryAnalytics({ selected, entries }: { selected: MetricShot; entries: MetricShot[] }) {
  const [first, setFirst] = useState('');
  const [second, setSecond] = useState('');
  const sessions = comparableSessionSummaries(entries);
  const slots = [sessions.find((entry) => entry.id === first), sessions.find((entry) => entry.id === second)];
  const cells = metricHeatCells(selected, entries);
  const count = cells.reduce((sum, cell) => sum + cell.count, 0);
  const max = Math.max(1, ...cells.map((cell) => cell.count));
  const outline = selected.outline_xy_mm;
  const scale = 45 / Math.max(1, ...outline.flat().map(Math.abs));
  const viewport = outline.map(([x, y]) => `${64 + x * scale},${52 - y * scale}`).join(' ');

  return (
    <details>
      <summary>Impact heatmap and session comparison</summary>
      {count > 0 ? (
        <>
          <p>Heatmap: {count} saved calibrated-input estimate(s), this player, club and calibration on this page.</p>
          <svg
            width="220"
            viewBox="0 0 128 104"
            role="img"
            aria-label="Heatmap of comparable calibrated impact estimates"
          >
            <defs>
              <clipPath id="metric-heat-outline">
                <polygon points={viewport} />
              </clipPath>
            </defs>
            <g clipPath="url(#metric-heat-outline)">
              {cells.map((cell) => (
                <rect
                  key={`${cell.x},${cell.y}`}
                  x={64 + cell.x * scale}
                  y={52 - (cell.y + cell.height) * scale}
                  width={cell.width * scale}
                  height={cell.height * scale}
                  fill="var(--color-accent)"
                  opacity={0.28 + (0.72 * cell.count) / max}
                >
                  <title>{cell.count} estimate(s) in this bin</title>
                </rect>
              ))}
            </g>
            <polygon points={viewport} fill="none" stroke="currentColor" />
          </svg>
        </>
      ) : (
        <p>No saved comparable estimates for this heatmap.</p>
      )}
      {sessions.length > 1 && (
        <>
          {(
            [
              ['A', first, setFirst],
              ['B', second, setSecond],
            ] as const
          ).map(([label, value, setValue]) => (
            <label key={label}>
              Compare session and club {label}
              <select value={value} onChange={(event) => setValue(event.target.value)}>
                <option value="">Choose one</option>
                {sessions.map(({ id, reference }) => (
                  <option key={id} value={id}>
                    {reference.session_id?.slice(0, 8)} · {reference.profile?.playerName} /{' '}
                    {reference.profile?.clubName} · {reference.calibration_id} ·{' '}
                    {reference.geometryRevision.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
          ))}
          {slots.map(
            (entry, index) =>
              entry && (
                <p key={index}>
                  {index === 0 ? 'A' : 'B'} · {entry.stats.count} estimate(s) · mean X/Y {entry.stats.x.toFixed(1)},{' '}
                  {entry.stats.y.toFixed(1)} mm
                  {entry.stats.rms !== null && ` · RMS spread ${entry.stats.rms.toFixed(1)} mm`}
                </p>
              )
          )}
          <p>
            Groups are shown separately. No samples are pooled across sessions or calibration revisions. Estimates are
            not physically validated.
          </p>
        </>
      )}
    </details>
  );
}
