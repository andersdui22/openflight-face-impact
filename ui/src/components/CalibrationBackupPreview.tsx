import { useEffect, useRef, useState } from 'react';
import { getServerOrigin } from '../utils/serverOrigin';
import { readCalibrationBackupPreview, type BackupCamera, type BackupPreview } from '../utils/calibrationBackupPreview';
import type { OpticsCandidate } from './RealShotCalibration';

const ZIP_LIMIT = 64 * 1024 * 1024;

export function CalibrationBackupPreview({
  camera,
  disabled,
  onUse,
  onClear,
}: {
  camera?: BackupCamera;
  disabled: boolean;
  onUse: (candidate: OpticsCandidate) => void;
  onClear: () => void;
}) {
  const [backup, setBackup] = useState<File | null>(null);
  const [preview, setPreview] = useState<BackupPreview | null>(null);
  const [selection, setSelection] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function review() {
    if (!camera || !backup || disabled || pending) return;
    if (!backup.size || backup.size > ZIP_LIMIT) {
      setError('Choose an OpenFlight calibration backup ZIP up to 64 MiB.');
      return;
    }
    const choice = preview?.kind === 'choose' && selection !== '' ? preview.choices[Number(selection)] : null;
    if (preview?.kind === 'choose' && !choice) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    setError('');
    try {
      const body = new FormData();
      body.append('backup', backup, 'OpenFlight-Calibration.zip');
      if (choice) body.append('selection', JSON.stringify({ profile: choice.profile, club_id: choice.club_id }));
      const response = await fetch(`${getServerOrigin()}/api/face-impact/camera-setup/calibration-rescue-preview`, {
        method: 'POST',
        headers: { 'X-OpenFlight-Camera-Setup': '1' },
        body,
        signal: controller.signal,
      });
      const value = await response.json().catch(() => null);
      if (!response.ok) throw new Error(value?.error ?? 'Local calibration backup review unavailable.');
      if (!controller.signal.aborted) {
        setPreview(readCalibrationBackupPreview(value, camera));
        setSelection('');
      }
    } catch (failure) {
      if (!controller.signal.aborted) {
        setPreview(null);
        setError(failure instanceof Error ? failure.message : 'Calibration backup could not be reviewed.');
      }
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <section className="impact-controls" aria-label="Reuse optics from backup">
      <h2>Reuse optics from backup</h2>
      <p>Review an OpenFlight calibration ZIP locally. This does not save a profile or change the camera.</p>
      {!camera && <p>Connect the original camera in its exact recorded mode first.</p>}
      <label>
        Calibration backup ZIP
        <input
          type="file"
          accept=".zip,application/zip"
          disabled={disabled || pending || !camera}
          onChange={(event) => {
            request.current?.abort();
            setBackup(event.target.files?.[0] ?? null);
            setPreview(null);
            setSelection('');
            setError('');
            onClear();
          }}
        />
      </label>
      {preview?.kind === 'choose' && (
        <label>
          Saved optics profile
          <select
            value={selection}
            disabled={disabled || pending}
            onChange={(event) => setSelection(event.target.value)}
          >
            <option value="">Choose one matching profile</option>
            {preview.choices.map((choice, index) => (
              <option key={JSON.stringify([choice.profile, choice.club_id])} value={index}>
                Backup profile {choice.profile} · {choice.club || choice.club_id}
              </option>
            ))}
          </select>
        </label>
      )}
      <button
        type="button"
        disabled={disabled || pending || !camera || !backup || (preview?.kind === 'choose' && selection === '')}
        onClick={() => void review()}
      >
        {pending ? 'Verifying original checkerboard frames…' : 'Review calibration backup'}
      </button>
      {error && <p role="alert">{error}</p>}
      {preview?.kind === 'verified' && (
        <>
          <p role="status">
            Optics reproduced from {preview.fitImages} original fit frames and {preview.validationImages} independent
            checks. No club geometry was imported.
          </p>
          <button type="button" disabled={disabled || pending || !camera} onClick={() => onUse(preview.candidate)}>
            Open Club Library with verified optics
          </button>
        </>
      )}
    </section>
  );
}
