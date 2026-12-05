import { useId, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import { impactDensityBand, impactDensityScale } from '../utils/realShotMetricHistory';
import type { ShotHistoryFilters } from './RealShotOutcomeHistory';

type Point = [number, number];
type Estimates = {
  count: number;
  mean_xy_mm: Point;
  population_covariance_mm2: [Point, Point] | null;
  rms_spread_mm: number | null;
  mean_radial_distance_mm?: number;
  counts_within_face_origin_mm?: Record<5 | 10 | 15, number>;
  axis_population_std_mm?: Point | null;
  spread_ellipse?: { semi_axes_mm: Point; major_angle_deg: number } | null;
};
type ArchiveEstimateGroup = Estimates & {
  group_id: string;
  player_name: string;
  club_name: string;
  calibration_id: string;
  club_model_id: string;
  geometryRevision: string;
  recording_source: string;
  hypothesis_method: string;
  evidence_class: 'calibrated_input_estimate';
  physically_validated: false;
  sessions: (Estimates & { session_id: string })[];
  session_count: number;
  sessions_truncated: boolean;
  outline_xy_mm: Point[];
  heatmap: { origin_xy_mm: Point; cell_size_xy_mm: Point; counts_low_to_high_y: number[][] };
  plotted_estimates?: { points_xy_mm_newest_saved_first: Point[]; limit: number; truncated: boolean };
};
export type ArchiveAnalytics = {
  schema: 'openflight-metric-analytics-v1';
  scope: 'all_matching_archive_rows';
  physical_statistics: null;
  physical_statistics_status: 'no_physically_validated_admission_path';
  counts: {
    records: number;
    withheld: number;
    ineligible: number;
    repeat_evidence: number;
    eligible_estimates: number;
  };
  estimate_group_count: number;
  estimate_groups_truncated: boolean;
  estimate_groups: ArchiveEstimateGroup[];
};

function groupLabel(group: ArchiveEstimateGroup) {
  return `${group.player_name} / ${group.club_name} · ${group.calibration_id} · ${group.geometryRevision.slice(0, 8)} · ${group.recording_source} · ${group.hypothesis_method}`;
}

type PlotMode = 'heatmap' | 'points';

function ArchiveImpactPlot({ group, mode }: { group: ArchiveEstimateGroup; mode: PlotMode }) {
  const clipId = useId();
  const outline = group.outline_xy_mm;
  const scale = 45 / Math.max(1, ...outline.flat().map(Math.abs));
  const viewport = outline.map(([x, y]) => `${64 + x * scale},${52 - y * scale}`).join(' ');
  const {
    origin_xy_mm: [minX, minY],
    cell_size_xy_mm: [width, height],
    counts_low_to_high_y: counts,
  } = group.heatmap;
  const bins = counts.flat();
  const validCounts =
    Number.isSafeInteger(group.count) &&
    group.count > 0 &&
    bins.every((count) => Number.isSafeInteger(count) && count >= 0) &&
    bins.reduce((total, count) => total + count, 0) === group.count;
  const source = group.plotted_estimates;
  const points = source?.points_xy_mm_newest_saved_first;
  const validPoints =
    source &&
    Number.isSafeInteger(source.limit) &&
    source.limit > 0 &&
    source.limit <= 256 &&
    Number.isSafeInteger(group.count) &&
    group.count > 0 &&
    source.truncated === group.count > source.limit &&
    Array.isArray(points) &&
    points.length === Math.min(group.count, source.limit) &&
    points.every((point) => Array.isArray(point) && point.length === 2 && point.every(Number.isFinite));
  const [meanX, meanY] = [64 + group.mean_xy_mm[0] * scale, 52 - group.mean_xy_mm[1] * scale];
  const ellipse = group.spread_ellipse;
  if (mode === 'heatmap' && !validCounts)
    return <p>Heatmap unavailable: bin counts do not match the selected estimate group.</p>;
  if (mode === 'points' && !validPoints) return <p>Exact point details are unavailable for this estimate group.</p>;
  return (
    <figure style={{ marginInline: 0, maxWidth: '21rem' }}>
      <svg
        width="100%"
        viewBox="0 0 128 104"
        role="img"
        aria-label={
          mode === 'heatmap'
            ? 'Full archive heatmap for selected estimate group'
            : 'Exact archived conditional impact positions'
        }
      >
        <defs>
          <clipPath id={clipId}>
            <polygon points={viewport} />
          </clipPath>
        </defs>
        <polygon points={viewport} fill="#edf1f3" />
        <g clipPath={`url(#${clipId})`}>
          {mode === 'heatmap' &&
            counts.flatMap((row, y) =>
              row.map(
                (count, x) =>
                  count > 0 && (
                    <rect
                      key={`${x},${y}`}
                      x={64 + (minX + x * width) * scale}
                      y={52 - (minY + (y + 1) * height) * scale}
                      width={width * scale}
                      height={height * scale}
                      fill={impactDensityBand(count, group.count)?.color}
                      stroke="#f8fafc"
                      strokeWidth="0.22"
                    >
                      <title>
                        {count} estimate(s) in this bin · {((100 * count) / group.count).toFixed(1)}% of group
                      </title>
                    </rect>
                  )
              )
            )}
          {mode === 'points' &&
            points
              ?.slice()
              .reverse()
              .map(([x, y], i) => {
                const newest = i === points.length - 1;
                return (
                  <circle
                    key={i}
                    cx={64 + x * scale}
                    cy={52 - y * scale}
                    r={newest ? 2 : 1.15}
                    fill={newest ? '#145d9c' : '#557890'}
                    opacity={newest ? 1 : 0.72}
                    stroke={newest ? '#ffffff' : undefined}
                    strokeWidth={newest ? '0.55' : undefined}
                  >
                    <title>
                      {newest ? 'Newest saved estimate' : 'Saved estimate'} · X {x}, Y {y} mm
                    </title>
                  </circle>
                );
              })}
        </g>
        <polygon points={viewport} fill="none" stroke="#435161" />
        {ellipse && (
          <ellipse
            cx={meanX}
            cy={meanY}
            rx={ellipse.semi_axes_mm[0] * scale}
            ry={ellipse.semi_axes_mm[1] * scale}
            fill="none"
            stroke="#263949"
            strokeDasharray="2 2"
            transform={`rotate(${-ellipse.major_angle_deg}, ${meanX}, ${meanY})`}
          >
            <title>One-standard-deviation spread ellipse, not a confidence region</title>
          </ellipse>
        )}
        <circle cx={meanX} cy={meanY} r="1.8" fill="#24394d" stroke="#ffffff" strokeWidth="0.5">
          <title>Mean estimated impact</title>
        </circle>
      </svg>
      {mode === 'heatmap' ? (
        <figcaption>
          Concentration per bin as a share of the selected group. Red means more estimates, not a poor strike.
          <ul aria-label="Heatmap concentration scale" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
            {impactDensityScale.map(({ color, label }) => (
              <li key={color}>
                <span aria-hidden="true" style={{ color, marginInlineEnd: '0.35em' }}>
                  ■
                </span>
                {label}
              </li>
            ))}
          </ul>
        </figcaption>
      ) : (
        <figcaption>
          {source?.truncated
            ? `Showing ${points?.length} newest saved positions of ${group.count}; summary and heatmap include the full group.`
            : `Showing all ${group.count} saved positions in this group.`}{' '}
          Blue dot with a white ring: newest saved estimate, not the latest camera exposure. Overlapping positions may
          share a dot.
        </figcaption>
      )}
    </figure>
  );
}

function EstimateSummary({ result }: { result: Estimates }) {
  const { mean_xy_mm: mean, rms_spread_mm: spread, population_covariance_mm2: covariance } = result;
  return (
    <p>
      {result.count} estimate(s) · mean X/Y {mean[0].toFixed(1)}, {mean[1].toFixed(1)} mm ·{' '}
      {spread === null ? 'too few estimates for spread' : `RMS spread ${spread.toFixed(1)} mm`}
      {result.mean_radial_distance_mm !== undefined &&
        ` · mean distance from face origin ${result.mean_radial_distance_mm.toFixed(1)} mm`}
      {result.axis_population_std_mm &&
        ` · X/Y standard deviation ${result.axis_population_std_mm.map((value) => value.toFixed(1)).join(' / ')} mm`}
      {covariance &&
        ` · covariance XX/XY/YY ${[covariance[0][0], covariance[0][1], covariance[1][1]].map((value) => value.toFixed(2)).join(' / ')} mm²`}
    </p>
  );
}

function EstimateOriginBands({ result }: { result: Estimates }) {
  const within = result.counts_within_face_origin_mm;
  if (!within) return null;
  const thresholds = [5, 10, 15] as const;
  const counts = thresholds.map((threshold) => within[threshold]);
  if (
    !Number.isSafeInteger(result.count) ||
    result.count <= 0 ||
    counts.some(
      (count, index) => !Number.isSafeInteger(count) || count > result.count || count < (counts[index - 1] ?? 0)
    )
  )
    return null;
  return (
    <dl aria-label="Estimate distribution from face origin">
      {thresholds.map((threshold) => (
        <div key={threshold}>
          <dt>Within {threshold} mm</dt>
          <dd>
            {within[threshold]} / {result.count} ({((100 * within[threshold]) / result.count).toFixed(1)}%)
          </dd>
        </div>
      ))}
    </dl>
  );
}

function ArchiveGroupDetails({ group }: { group: ArchiveEstimateGroup }) {
  const [plot, setPlot] = useState<PlotMode>('heatmap');
  const [first, setFirst] = useState('');
  const [second, setSecond] = useState('');
  const selected = [first, second].map((id) => group.sessions.find((session) => session.session_id === id));
  return (
    <>
      <EstimateSummary result={group} />
      <EstimateOriginBands result={group} />
      <p>Face-origin distance uses the X/Y projection, not arc length on a curved face or a measured sweet spot.</p>
      <div role="group" aria-label="Impact visualization">
        <button type="button" aria-pressed={plot === 'heatmap'} onClick={() => setPlot('heatmap')}>
          Heatmap
        </button>
        <button type="button" aria-pressed={plot === 'points'} onClick={() => setPlot('points')}>
          Saved positions
        </button>
      </div>
      <ArchiveImpactPlot group={group} mode={plot} />
      {group.spread_ellipse && <p>Dashed ellipse: one-standard-deviation spread, not a confidence region.</p>}
      <p>{group.session_count} session(s) in this compatibility group.</p>
      {group.sessions_truncated && (
        <p>Only the newest {group.sessions.length} sessions are listed; group totals are not truncated.</p>
      )}
      {group.sessions.length > 1 && (
        <>
          {(
            [
              ['A', first, setFirst],
              ['B', second, setSecond],
            ] as const
          ).map(([label, value, setValue]) => (
            <label key={label}>
              Compare archived session {label}
              <select value={value} onChange={(event) => setValue(event.target.value)}>
                <option value="">Choose one</option>
                {group.sessions.map(({ session_id: id }) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
              </select>
            </label>
          ))}
          {selected.map(
            (row, index) =>
              row && (
                <div key={index}>
                  <p>
                    {index === 0 ? 'A' : 'B'} · session {row.session_id}
                  </p>
                  <EstimateSummary result={row} />
                  <EstimateOriginBands result={row} />
                </div>
              )
          )}
        </>
      )}
    </>
  );
}

export function ArchiveAnalyticsReport({ report }: { report: ArchiveAnalytics }) {
  const [selection, setSelection] = useState('');
  const { counts, estimate_groups: groups } = report;
  const selected = groups.find((group) => group.group_id === selection) ?? groups[0];
  return (
    <>
      <p role="status">
        {counts.records} matching archive reviews across all pages: {counts.eligible_estimates} eligible estimate(s),{' '}
        {counts.withheld} withheld, {counts.ineligible} ineligible, {counts.repeat_evidence} repeat evidence.
      </p>
      <p>Physical statistics unavailable: no physically validated admission path.</p>
      <p>
        Conditional estimates only. Calibration, face geometry, recording source and hypothesis method must match.
        Spread and covariance describe estimates, not measurement uncertainty, accuracy or repeatability.
      </p>
      {report.estimate_groups_truncated && (
        <p>
          Only the newest {groups.length} of {report.estimate_group_count} groups are listed; archive counts are not
          truncated.
        </p>
      )}
      {selected ? (
        <>
          <label>
            Archive estimate group
            <select value={selected.group_id} onChange={(event) => setSelection(event.target.value)}>
              {groups.map((group) => (
                <option key={group.group_id} value={group.group_id}>
                  {groupLabel(group)}
                </option>
              ))}
            </select>
          </label>
          <ArchiveGroupDetails key={selected.group_id} group={selected} />
        </>
      ) : (
        <p>No comparable conditional estimates match the applied review filters.</p>
      )}
    </>
  );
}

export function RealShotHistoryAnalytics({ filters }: { filters?: ShotHistoryFilters }) {
  const [report, setReport] = useState<ArchiveAnalytics>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  async function load() {
    setPending(true);
    setError('');
    setReport(undefined);
    try {
      const result: ArchiveAnalytics = await (await setupRequest('continuous-metric-analytics', { filters })).json();
      if (
        result.schema !== 'openflight-metric-analytics-v1' ||
        result.scope !== 'all_matching_archive_rows' ||
        result.physical_statistics !== null ||
        result.physical_statistics_status !== 'no_physically_validated_admission_path' ||
        !result.estimate_groups.every(
          (group) => group.evidence_class === 'calibrated_input_estimate' && group.physically_validated === false
        )
      ) {
        throw new Error('Unsupported archive analytics response.');
      }
      setReport(result);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Archive analytics unavailable.');
    } finally {
      setPending(false);
    }
  }
  return (
    <details>
      <summary>Impact heatmap and session comparison · full archive</summary>
      <p>Uses the applied review filters, not the current page or a transient estimate.</p>
      <button type="button" disabled={pending} onClick={() => void load()}>
        {pending ? 'Reading archive analytics…' : 'Load full archive analytics'}
      </button>
      {error && <p role="alert">{error}</p>}
      {report && <ArchiveAnalyticsReport report={report} />}
    </details>
  );
}
