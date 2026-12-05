import { useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { ShotHistoryFilters } from './RealShotOutcomeHistory';

type Receipt = {
  preview_sha256: string;
  adds: number;
  unchanged: number;
  local_exists: number;
  conflicts: number;
  excluded: number;
};
type SavedOutcome = {
  session_id: string;
  shot_id: string;
  saved_at_utc: string;
  excluded_at_utc: string | null;
  source: string;
  club_id: string | null;
};
type ImportedPage = { outcomes: SavedOutcome[]; has_older: boolean };

function download(value: unknown) {
  const link = document.createElement('a');
  const url = URL.createObjectURL(new Blob([JSON.stringify(value)], { type: 'application/json' }));
  link.href = url;
  link.download = 'openflight-automatic-shot-history-v1.json';
  try {
    link.click();
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

async function request(action: string, data: object = {}) {
  return (await setupRequest(`history-transfer-${action}`, data)).json();
}

export function RealShotHistoryTransfer({ sessionId, filters }: { sessionId?: string; filters: ShotHistoryFilters }) {
  const [file, setFile] = useState<File | null>(null);
  const [review, setReview] = useState<{ backup: unknown; receipt: Receipt }>();
  const [history, setHistory] = useState<ImportedPage>();
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'History transfer is unavailable.');
    } finally {
      setBusy(false);
    }
  }

  async function openImported(start = 0) {
    setHistory(await request('list', { offset: start }));
    setOffset(start);
  }

  const identity = (row: SavedOutcome) => JSON.stringify([row.session_id, row.shot_id]);
  const active = history?.outcomes.find((row) => identity(row) === selected) ?? history?.outcomes.at(-1);

  return (
    <details aria-label="Automatic shot history transfer">
      <summary>Automatic shot history transfer</summary>
      <p>
        Export metadata for the selected registration’s session, up to 100 outcomes matching the applied filters. Both
        included and excluded outcomes are preserved. No camera recordings, measured values, or logs are exported.
      </p>
      <button
        type="button"
        disabled={busy || !sessionId}
        onClick={() =>
          void run(async () =>
            download(
              await request('export', {
                filters: { ...filters, session_id: sessionId },
              })
            )
          )
        }
      >
        Export selected session metadata
      </button>
      <label>
        Choose automatic-shot history backup
        <input
          type="file"
          accept="application/json,.json"
          disabled={busy}
          onChange={(event) => {
            setFile(event.currentTarget.files?.[0] ?? null);
            setReview(undefined);
          }}
        />
      </label>
      <button
        type="button"
        disabled={!file || busy}
        onClick={() =>
          void run(async () => {
            setReview(undefined);
            if (!file || file.size > 64 * 1024)
              throw new Error('Choose an automatic-shot history backup up to 64 KiB.');
            const backup: unknown = JSON.parse(await file.text());
            const receipt: Receipt = await request('preview', { backup });
            setReview({ backup, receipt });
          })
        }
      >
        Preview history restore
      </button>
      {review && (
        <section aria-label="History restore preview">
          <p>
            Adds {review.receipt.adds} metadata record(s). Leaves {review.receipt.unchanged} matching,{' '}
            {review.receipt.local_exists} original local, and {review.receipt.conflicts} conflicting record(s)
            unchanged. {review.receipt.excluded} source record(s) were excluded.
          </p>
          <button
            type="button"
            disabled={busy || review.receipt.adds === 0}
            onClick={() =>
              void run(async () => {
                setReview(undefined);
                const result = await request('restore', {
                  backup: review.backup,
                  preview_sha256: review.receipt.preview_sha256,
                });
                setNotice(`Added ${result.added} unverified history record(s).`);
                await openImported();
              })
            }
          >
            Add unverified history
          </button>
        </section>
      )}
      <button type="button" disabled={busy} onClick={() => void run(() => openImported())}>
        Reopen imported history
      </button>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {history && (
        <section aria-label="Imported history records">
          <p>Imported metadata is unverified and never used as a local shot, estimate, or physical measurement.</p>
          {active ? (
            <>
              <label>
                Imported outcome
                <select value={identity(active)} onChange={(event) => setSelected(event.target.value)}>
                  {history.outcomes.map((row) => (
                    <option key={identity(row)} value={identity(row)}>
                      {row.session_id.slice(0, 8)} / {row.shot_id.slice(0, 8)} ·{' '}
                      {row.excluded_at_utc ? 'Excluded at source' : 'Included at source'}
                    </option>
                  ))}
                </select>
              </label>
              <p>
                Original session: {active.session_id} · Shot: {active.shot_id}
              </p>
              <p>
                Source: {active.source} · Club ID: {active.club_id ?? 'not assigned'} · Saved: {active.saved_at_utc}
              </p>
              {active.excluded_at_utc && <p>Excluded at source: {active.excluded_at_utc}</p>}
            </>
          ) : (
            <p>No imported metadata.</p>
          )}
          {(offset > 0 || history.has_older) && (
            <>
              <button
                type="button"
                disabled={busy || offset === 0}
                onClick={() => void run(() => openImported(Math.max(0, offset - 100)))}
              >
                Newer imported outcomes
              </button>
              <button
                type="button"
                disabled={busy || !history.has_older}
                onClick={() => void run(() => openImported(offset + 100))}
              >
                Older imported outcomes
              </button>
            </>
          )}
        </section>
      )}
    </details>
  );
}
