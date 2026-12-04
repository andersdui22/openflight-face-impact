import { useRef, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import {
  RealShotOutcomeHistory,
  ShotHistoryFilter,
  type ShotHistoryFilters,
  type ShotHistoryOptions,
} from './RealShotOutcomeHistory';
import { RealShotHistoryAnalytics } from './RealShotHistoryAnalytics';
import {
  archivedMetricEstimates,
  makeMetricShot,
  metricGroupKey,
  metricShotKey,
  metricSummary,
  type MetricPoint as Point,
  type MetricProfile,
  type MetricReview,
  type MetricShot,
} from '../utils/realShotMetricHistory';

function diagram(outline: Point[], impact: MetricShot['impact']) {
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

function downloadHistory(entries: MetricShot[]) {
  const blob = new Blob([JSON.stringify({ schema: 'openflight-metric-history-v1', estimates: entries }, null, 2)], {
    type: 'application/json',
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = 'openflight-metric-estimates.json';
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function groupLabel(shot: MetricShot) {
  const { profile, calibration_id, club_model_id, geometryRevision } = shot;
  return `${profile ? `${profile.playerName} / ${profile.clubName}` : `Unassigned · ${shot.recording_id.slice(0, 8)}`} · ${club_model_id} · ${calibration_id} · ${geometryRevision.slice(0, 8)}`;
}

export function RealShotMetricReview({
  recordingId,
  profile = null,
}: {
  recordingId?: string;
  profile?: MetricProfile | null;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [history, setHistory] = useState<MetricShot[]>([]);
  const [unresolved, setUnresolved] = useState(0);
  const [offset, setOffset] = useState(0);
  const [filters, setFilters] = useState<ShotHistoryFilters>();
  const [options, setOptions] = useState<ShotHistoryOptions>({ player_id: [], club_id: [], session_id: [] });
  const [hasOlder, setHasOlder] = useState(false);
  const [historyError, setHistoryError] = useState('');
  const [transient, setTransient] = useState<MetricShot | null>(null);
  const [groupSelection, setGroupSelection] = useState('');
  const [shotSelection, setShotSelection] = useState('');
  const [rejected, setRejected] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const historyRequest = useRef(0);
  const entries = transient
    ? [...history.filter((row) => metricShotKey(row) !== metricShotKey(transient)), transient]
    : history;
  const groups = new Map(entries.map((shot) => [metricGroupKey(shot), shot]));
  const group = groups.has(groupSelection) ? groupSelection : (Array.from(groups.keys()).at(-1) ?? '');
  const shots = entries.filter((shot) => metricGroupKey(shot) === group);
  const selected = shots.find((shot) => metricShotKey(shot) === shotSelection) ?? shots.at(-1);
  const stats = metricSummary(shots);

  async function reloadHistory(pageOffset = 0, nextFilters = filters) {
    const request = ++historyRequest.current;
    try {
      const {
        shots: rows,
        has_older: older,
        options: nextOptions,
      } = await (await setupRequest('continuous-metric-history', { offset: pageOffset, filters: nextFilters })).json();
      if (request !== historyRequest.current) return;
      setFilters(nextFilters);
      if (nextOptions) setOptions(nextOptions);
      setOffset(pageOffset);
      setHasOlder(older === true);
      const estimates = archivedMetricEstimates(rows);
      setHistory(estimates);
      setUnresolved(rows.length - estimates.length);
    } catch (failure) {
      if (request === historyRequest.current) {
        setHistoryError(failure instanceof Error ? failure.message : 'Metric history could not be read.');
      }
    }
  }

  async function review() {
    if (!file || !recordingId) return;
    setBusy(true);
    setRejected(false);
    setError('');
    try {
      if (file.size > 64 * 1024) throw new Error('Choose a contact evidence file up to 64 KiB.');
      const evidence = JSON.parse(await file.text());
      const response = await setupRequest('continuous-impact-review', {
        id: recordingId,
        evidence,
        history_profile: profile?.guest === false ? profile : undefined,
      });
      const result: MetricReview = await response.json();
      setHistoryError(result.history_error ?? '');
      if (!result.impact) {
        setRejected(true);
        setTransient(null);
      } else {
        const shot = result.archived ? (result as MetricShot) : makeMetricShot(result, recordingId, profile);
        setGroupSelection(metricGroupKey(shot));
        setShotSelection(metricShotKey(shot));
        setTransient(result.archived ? null : shot);
        if (result.archived)
          setHistory((older) => [...older.filter((entry) => metricShotKey(entry) !== metricShotKey(shot)), shot]);
      }
      if (result.archived) await reloadHistory();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Contact review failed.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <RealShotOutcomeHistory />
      <details
        aria-label="Calibrated contact evidence and metric history"
        onToggle={(event) => {
          if (event.currentTarget.open) {
            setHistoryError('');
            void reloadHistory();
          }
        }}
      >
        <summary>Review calibrated contact evidence and metric history</summary>
        {recordingId && (
          <>
            <p>
              Review requires independent calibrated evidence from the original recording; ordinary 2D replay is not
              sufficient.
            </p>
            <p>
              New estimates: {profile ? `${profile.playerName} / ${profile.clubName}` : 'Unassigned player / club'}.
              {profile?.guest
                ? ' Guest estimates are not saved permanently.'
                : profile
                  ? ' Reviews are saved to the Face Impact session archive.'
                  : ' Select a saved player and club to archive this review.'}
            </p>
            <label>
              Calibrated contact evidence JSON
              <input
                type="file"
                accept=".json,application/json"
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
            </label>
            <button disabled={!file || busy} onClick={() => void review()}>
              Review candidate impact
            </button>
            {error && <p role="alert">{error}</p>}
            {rejected && (
              <p role="status">No supported metric impact for this review: contact evidence is insufficient.</p>
            )}
          </>
        )}
        {historyError && <p role="alert">{historyError}</p>}
        <ShotHistoryFilter prefix="Review" options={options} onApply={(next) => void reloadHistory(0, next)} />
        {(offset > 0 || hasOlder) && (
          <p>
            <button disabled={offset === 0} onClick={() => void reloadHistory(Math.max(0, offset - 200))}>
              Newer reviews
            </button>
            <button disabled={!hasOlder} onClick={() => void reloadHistory(offset + 200)}>
              Older reviews
            </button>
          </p>
        )}
        {unresolved > 0 && <p>{unresolved} saved review(s) withheld a metric result.</p>}
        {!selected ? (
          <p>No saved metric estimates on this page.</p>
        ) : (
          <>
            <label>
              Player, club and calibration
              <select
                value={group}
                onChange={(event) => {
                  setGroupSelection(event.target.value);
                  setShotSelection('');
                }}
              >
                {Array.from(groups, ([id, shot]) => (
                  <option key={id} value={id}>
                    {groupLabel(shot)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Metric estimate
              <select value={metricShotKey(selected)} onChange={(event) => setShotSelection(event.target.value)}>
                {shots.map((shot) => (
                  <option key={metricShotKey(shot)} value={metricShotKey(shot)}>
                    {new Date(shot.savedAt).toLocaleString()} · {shot.recording_id.slice(0, 8)} · frames{' '}
                    {shot.departure_bracket_indexes.join('–')}
                    {shot === transient ? ' · not saved' : ''}
                  </option>
                ))}
              </select>
            </label>
            <p>Estimated from supplied calibrated evidence. Not physically validated.</p>
            {diagram(selected.outline_xy_mm, selected.impact)}
            <p>
              {selected.impact.radial_mm.toFixed(1)} mm from face center; box shows variation across supplied
              hypotheses.
            </p>
            {stats && (
              <p>
                {stats.count} reviewed shot(s) on this page with this calibration · mean X/Y {stats.x.toFixed(1)},{' '}
                {stats.y.toFixed(1)} mm
                {stats.rms !== null && ` · RMS spread ${stats.rms.toFixed(1)} mm`}
              </p>
            )}
            <button onClick={() => downloadHistory(shots)}>Export selected metric history</button>
            {selected !== transient && <RealShotHistoryAnalytics selected={selected} entries={history} />}
          </>
        )}
      </details>
    </>
  );
}
