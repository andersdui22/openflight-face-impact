import { useRef, useState } from 'react';
import {
  exportStaticOpticsBackup,
  maxStaticOpticsBackupBytes,
  previewStaticOpticsRestore,
  restoreStaticOpticsBackup,
} from '../utils/staticReviewOptics';
import type { OpticsCandidate } from './RealShotCalibration';

const failureText = (failure: unknown) =>
  failure instanceof Error ? failure.message : 'The static optics backup could not be opened.';

export function StaticReviewOpticsBackup({
  count,
  disabled,
  onRestore,
}: {
  count: number;
  disabled: boolean;
  onRestore: (candidates: OpticsCandidate[]) => void;
}) {
  const [preview, setPreview] = useState<ReturnType<typeof previewStaticOpticsRestore>>();
  const [error, setError] = useState('');
  const [saved, setSaved] = useState('');
  const [selectedName, setSelectedName] = useState('');
  const choice = useRef(0);

  function exportCopy() {
    setError('');
    try {
      const url = URL.createObjectURL(new Blob([exportStaticOpticsBackup()], { type: 'application/json' }));
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'OpenFlight-Static-Camera-Optics.json';
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) {
      setError(failureText(failure));
    }
  }

  async function inspect(file?: File) {
    const revision = ++choice.current;
    setPreview(undefined);
    setSaved('');
    setSelectedName(file?.name ?? '');
    setError('');
    if (!file) return;
    try {
      if (file.size > maxStaticOpticsBackupBytes) throw new Error('The static optics backup is too large.');
      const raw = await file.text();
      if (choice.current === revision) setPreview(previewStaticOpticsRestore(raw));
    } catch (failure) {
      if (choice.current === revision) setError(failureText(failure));
    }
  }

  function apply() {
    if (!preview) return;
    setError('');
    try {
      onRestore(restoreStaticOpticsBackup(preview));
      setSaved(`Added ${preview.additions.length} static optics fits without replacing existing data.`);
      setPreview(undefined);
    } catch (failure) {
      setError(failureText(failure));
    }
  }

  return (
    <details aria-label="Static camera optics backup" className="static-pair-review">
      <summary>Back up static camera optics</summary>
      <p>
        {count} saved optics fits. This private backup contains camera identities and optics, not images, club profiles,
        or synchronized camera data. Restoring it does not change live calibration.
      </p>
      <fieldset disabled={disabled}>
        <legend>Static optics backup file</legend>
        <button type="button" disabled={!count} onClick={exportCopy}>
          Export static optics backup
        </button>
        <label>
          Preview static optics backup
          <input
            type="file"
            accept=".json,application/json"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = '';
              void inspect(file);
            }}
          />
        </label>
        {preview && (
          <>
            <p>Reviewing: {selectedName}</p>
            <p role="status">
              {preview.additions.length} new optics fits · {preview.identicalCount} already saved. No changes written.
            </p>
            <ul>
              {preview.additions.map((row) => (
                <li key={row.candidate_sha256}>
                  {String(row.mode.width)} × {String(row.mode.height)} · {String(row.mode.pixel_format)} · source{' '}
                  {row.recording_id.slice(0, 8)}
                </li>
              ))}
            </ul>
            <button type="button" disabled={!preview.additions.length} onClick={apply}>
              Add new static optics fits
            </button>
          </>
        )}
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {saved && <p role="status">{saved}</p>}
    </details>
  );
}
