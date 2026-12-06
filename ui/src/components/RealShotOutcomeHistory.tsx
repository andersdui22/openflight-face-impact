import { RealShotLiveImpact, type LiveImpact } from './RealShotLiveImpact';
import { useRef, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import { downloadLiveResultsCsv, downloadLiveSessionBundle } from '../utils/faceImpactRecordingDownload';
import { readClubBag } from '../utils/realShotNamedClubStore';
import { SavedLiveContactEvidence, type SavedContactEvidence } from './SavedLiveContactEvidence';
import { RealShotHistoryTransfer } from './RealShotHistoryTransfer';
import { liveImpactBlockerExplanations } from '../utils/liveImpactBlockers';

export type ShotHistoryFilters = {
  player_id: string;
  club_id: string;
  session_id: string;
  date_from: string;
  date_to: string;
};
export type ShotHistoryOptions = Record<'player_id' | 'club_id' | 'session_id', string[]>;
const blank: ShotHistoryFilters = { player_id: '', club_id: '', session_id: '', date_from: '', date_to: '' };
const noOptions: ShotHistoryOptions = { player_id: [], club_id: [], session_id: [] };
function historyLabel(field: keyof ShotHistoryOptions, value: string) {
  const bag = readClubBag();
  if (field === 'player_id') {
    if (value === 'default') return 'Default player';
    if (value === 'guest') return 'Guest';
    return bag.players.find((profile) => profile.id === value)?.name ?? value;
  }
  if (field === 'club_id') {
    return (
      bag.profiles.find((profile) => profile.id === value)?.club ??
      (Array.isArray(bag.uncalibrated) ? bag.uncalibrated.find((profile) => profile?.id === value)?.club : undefined) ??
      value
    );
  }
  return value;
}

export function ShotHistoryFilter({
  options,
  onApply,
  prefix,
}: {
  options: ShotHistoryOptions;
  onApply: (filters: ShotHistoryFilters) => void;
  prefix: string;
}) {
  const [values, setValues] = useState(blank);
  const fields = [
    ['player_id', 'player'],
    ['club_id', 'club'],
    ['session_id', 'session'],
  ] as const;
  return (
    <form
      className="impact-controls__fields"
      onSubmit={(event) => {
        event.preventDefault();
        onApply(values);
      }}
    >
      {fields.map(([name, label]) => (
        <label key={name}>
          {prefix} {label}
          <select value={values[name]} onChange={(event) => setValues({ ...values, [name]: event.target.value })}>
            <option value="">All</option>
            {options[name].map((id) => (
              <option key={id} value={id}>
                {historyLabel(name, id)}
              </option>
            ))}
          </select>
        </label>
      ))}
      <label>
        {prefix} from date (UTC){' '}
        <input
          type="date"
          value={values.date_from}
          onChange={(event) => setValues({ ...values, date_from: event.target.value })}
        />
      </label>
      <label>
        {prefix} through date (UTC){' '}
        <input
          type="date"
          value={values.date_to}
          onChange={(event) => setValues({ ...values, date_to: event.target.value })}
        />
      </label>
      <button type="submit">Apply {prefix.toLowerCase()} filters</button>
    </form>
  );
}

type Outcome = {
  shot_id: string;
  session_id: string;
  savedAt: string;
  created_utc?: string;
  excluded_at_utc?: string;
  source?: string;
  player_id?: string;
  club_id?: string;
  club_label?: string;
  replay_recording_id?: string;
  replay_retention_error?: string;
  calibration_id?: string;
  algorithm_version: string;
  measurement_status: string;
  failure_reason: string | null;
  measurement_blockers?: string[];
  live_metric?: LiveImpact;
  departure_bracket_indexes?: [number, number];
  contact_evidence?: SavedContactEvidence;
};
type Page = { shots: Outcome[]; options: ShotHistoryOptions; has_older: boolean };

function outcomeKey(row: Outcome) {
  return JSON.stringify([row.session_id, row.shot_id]);
}

export function RealShotOutcomeHistory({
  desktop = false,
  visible = true,
  onOpenReplay,
}: { desktop?: boolean; visible?: boolean; onOpenReplay?: (recordingId: string) => void } = {}) {
  const [page, setPage] = useState<Page>();
  const [bundleOriginals, setBundleOriginals] = useState(false);
  const [csvSelection, setCsvSelection] = useState<{ sessionId: string; shotIds: string[] }>();
  const [offset, setOffset] = useState(0);
  const [filters, setFilters] = useState(blank);
  const [selection, setSelection] = useState('');
  const [showExcluded, setShowExcluded] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const sequence = useRef(0);
  const selected = page?.shots.find((row) => outcomeKey(row) === selection) ?? page?.shots.at(-1);
  const replayId = selected?.replay_recording_id;

  function toggleCsvSelection(row: Outcome) {
    setCsvSelection((current) => {
      if (!current) return { sessionId: row.session_id, shotIds: [row.shot_id] };
      if (current.sessionId !== row.session_id) return current;
      if (current.shotIds.includes(row.shot_id)) {
        const shotIds = current.shotIds.filter((id) => id !== row.shot_id);
        return shotIds.length ? { ...current, shotIds } : undefined;
      }
      return current.shotIds.length < 200 ? { ...current, shotIds: [...current.shotIds, row.shot_id] } : current;
    });
  }

  async function exportResults(sessionId: string, shotIds?: string[]) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await downloadLiveResultsCsv(sessionId, shotIds);
      setNotice('CSV downloaded. Conditional estimates are not physical measurements.');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Results could not be exported.');
    } finally {
      setBusy(false);
    }
  }

  async function exportBundle(sessionId: string, shotIds?: string[]) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await downloadLiveSessionBundle(sessionId, bundleOriginals, shotIds);
      setNotice('Session evidence export requested. Only retained original media can be included.');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Session evidence could not be exported.');
    } finally {
      setBusy(false);
    }
  }

  async function load(start: number, next: ShotHistoryFilters, excluded = showExcluded) {
    const token = ++sequence.current;
    try {
      const result = await (
        await setupRequest('continuous-outcome-history', {
          offset: start,
          filters: next,
          ...(excluded ? { excluded: true } : {}),
        })
      ).json();
      if (sequence.current !== token) return;
      setPage(result);
      setOffset(start);
      setFilters(next);
      setError('');
    } catch (failure) {
      if (sequence.current === token)
        setError(failure instanceof Error ? failure.message : 'Shot history unavailable.');
    }
  }

  function switchView(next: boolean) {
    setShowExcluded(next);
    setPage(undefined);
    setSelection('');
    setOffset(0);
    setFilters(blank);
    setNotice('');
    void load(0, blank, next);
  }

  async function exclude(row: Outcome, restore: boolean) {
    if (
      !restore &&
      !window.confirm('Mark this one registration as false? It will be hidden from history; the record is retained.')
    )
      return;
    setBusy(true);
    setNotice('');
    try {
      const result = await (
        await setupRequest('continuous-exclude-outcome', {
          session_id: row.session_id,
          shot_id: row.shot_id,
          restore,
        })
      ).json();
      if (!result.updated) throw new Error('The saved live registration was not found.');
      setNotice(
        restore
          ? 'Restored the selected registration to normal history.'
          : 'Excluded the selected registration. It can be restored later.'
      );
      await load(0, filters);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Shot history could not be updated.');
    } finally {
      setBusy(false);
    }
  }

  const withholdingReasons =
    selected?.measurement_status === 'withheld' ? liveImpactBlockerExplanations(selected.measurement_blockers) : [];
  return (
    <details
      aria-label="Automatic shot history"
      open={desktop ? visible : undefined}
      onToggle={(event) => {
        if (event.currentTarget.open) void load(offset, filters);
      }}
    >
      <summary hidden={desktop}>Automatic shot history</summary>
      <p>
        Reopen saved outcomes without camera frames. A confirmed registration is not a verified physical impact
        measurement.
      </p>
      <div className="impact-controls__fields" aria-label="Automatic shot history views">
        <button type="button" aria-pressed={!showExcluded} disabled={busy} onClick={() => switchView(false)}>
          Included registrations
        </button>
        <button type="button" aria-pressed={showExcluded} disabled={busy} onClick={() => switchView(true)}>
          Excluded registrations
        </button>
      </div>
      {showExcluded && <p>Excluded registrations are not counted in normal history or Face Impact statistics.</p>}
      <ShotHistoryFilter
        key={String(showExcluded)}
        prefix="Shot"
        options={page?.options ?? noOptions}
        onApply={(next) => void load(0, next)}
      />
      <button onClick={() => void load(offset, filters)}>Refresh shot history</button>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {selected && page ? (
        <>
          <label>
            Saved automatic registration
            <select value={outcomeKey(selected)} onChange={(event) => setSelection(event.target.value)}>
              {page.shots.map((row) => (
                <option key={outcomeKey(row)} value={outcomeKey(row)}>
                  {new Date(row.created_utc ?? row.savedAt).toLocaleString()} ·{' '}
                  {row.club_id ? row.club_label || historyLabel('club_id', row.club_id) : 'Club unassigned'} ·{' '}
                  {row.shot_id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <p>
            Player: {selected.player_id ? historyLabel('player_id', selected.player_id) : 'Unassigned'} · Session:{' '}
            {selected.session_id}
          </p>
          <p>
            Source: {selected.source ?? 'Not recorded'} · Calibration: {selected.calibration_id ?? 'None'} · Algorithm:{' '}
            {selected.algorithm_version}
          </p>
          <p>
            Status: {selected.measurement_status}. {selected.failure_reason}
          </p>
          {withholdingReasons.length > 0 && (
            <details key={`withholding-${outcomeKey(selected)}`} aria-label="Why Face Impact was withheld">
              <summary>Why no measured impact point?</summary>
              <ul>
                {withholdingReasons.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
              <p>Saving the shot does not establish a physical impact measurement.</p>
            </details>
          )}
          {selected.live_metric && <RealShotLiveImpact result={selected.live_metric} />}
          {selected.departure_bracket_indexes && (
            <p>Departure bracket: {selected.departure_bracket_indexes.join('–')} (frame indices, not sensor time).</p>
          )}
          <SavedLiveContactEvidence
            key={`endpoint-evidence-${outcomeKey(selected)}`}
            evidence={selected.contact_evidence}
            bracket={selected.departure_bracket_indexes}
          />
          <details aria-label="Export saved results">
            <summary>Export saved results</summary>
            <p>Excluded shots are marked; withheld or ineligible measurements have blank coordinates.</p>
            <button
              type="button"
              disabled={busy}
              onClick={() => void exportResults(selected.session_id, [selected.shot_id])}
            >
              Download selected shot CSV
            </button>
            <label>
              <input
                type="checkbox"
                checked={bundleOriginals}
                onChange={(event) => setBundleOriginals(event.target.checked)}
              />
              Include retained originals in evidence ZIP
            </label>
            <button
              type="button"
              disabled={busy}
              onClick={() => void exportBundle(selected.session_id, [selected.shot_id])}
            >
              Download selected shot evidence ZIP
            </button>
            <button type="button" disabled={busy} onClick={() => void exportBundle(selected.session_id)}>
              Download session evidence ZIP
            </button>
            <button type="button" disabled={busy} onClick={() => void exportResults(selected.session_id)}>
              Download full session CSV
            </button>
            <button
              type="button"
              disabled={
                busy ||
                (csvSelection !== undefined && csvSelection.sessionId !== selected.session_id) ||
                ((csvSelection?.shotIds.length ?? 0) >= 200 && !csvSelection?.shotIds.includes(selected.shot_id))
              }
              onClick={() => toggleCsvSelection(selected)}
            >
              {csvSelection?.shotIds.includes(selected.shot_id)
                ? 'Remove this shot from CSV selection'
                : 'Add this shot to CSV selection'}
            </button>
            {csvSelection && (
              <>
                <p>{csvSelection.shotIds.length} shots picked for CSV, from one session.</p>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void exportResults(csvSelection.sessionId, csvSelection.shotIds)}
                >
                  Download picked shots CSV
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void exportBundle(csvSelection.sessionId, csvSelection.shotIds)}
                >
                  Download evidence ZIP for these shots
                </button>
                <button type="button" disabled={busy} onClick={() => setCsvSelection(undefined)}>
                  Clear CSV selection
                </button>
              </>
            )}
          </details>
          {replayId && onOpenReplay && (
            <button type="button" disabled={busy} onClick={() => onOpenReplay(replayId)}>
              Replay original clip for selected shot
            </button>
          )}
          {selected.replay_retention_error && <p>Original clip not saved: {selected.replay_retention_error}.</p>}
          {showExcluded && selected.excluded_at_utc && (
            <p>Excluded: {new Date(selected.excluded_at_utc).toLocaleString()}</p>
          )}
          <button disabled={busy} onClick={() => void exclude(selected, showExcluded)}>
            {showExcluded ? 'Restore selected registration' : 'Mark selected registration as false'}
          </button>
        </>
      ) : (
        <p>
          {showExcluded
            ? 'No excluded automatic outcomes match this view.'
            : 'No saved automatic outcomes match this view.'}
        </p>
      )}
      <RealShotHistoryTransfer sessionId={selected?.session_id} filters={filters} />
      {(offset > 0 || page?.has_older) && (
        <p>
          <button disabled={offset === 0} onClick={() => void load(Math.max(0, offset - 200), filters)}>
            Newer outcomes
          </button>
          <button disabled={!page?.has_older} onClick={() => void load(offset + 200, filters)}>
            Older outcomes
          </button>
        </p>
      )}
    </details>
  );
}
