import { useState } from 'react';
import {
  encodeNamedProfileBackup,
  MAX_BACKUP_BYTES,
  parseNamedProfileBackup,
  planNamedProfileRestore,
  type ProfileBackup,
  type ProfileBag,
} from '../utils/realShotProfileBackup';

type RestorePlan = ReturnType<typeof planNamedProfileRestore>;
type Preview = { backup: ProfileBackup; baseline: string; plan: RestorePlan };

function downloadBackup(bag: ProfileBag) {
  const blob = new Blob([encodeNamedProfileBackup(bag)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'openflight-named-profiles-v1.json';
  try {
    link.click();
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

function buildPreview(backup: ProfileBackup, bag: ProfileBag): Preview {
  return { backup, baseline: JSON.stringify(bag), plan: planNamedProfileRestore(bag, backup) };
}

const conflictReason = {
  matching_name: 'name already used by a different ID',
  different_value: 'ID already used by a different saved profile',
  owner_conflict: 'the player also has a conflict',
};

export function RealShotProfileBackupPanel({
  bag,
  readCurrentBag,
  addProfiles,
  disabled = false,
}: {
  bag: ProfileBag;
  readCurrentBag: () => ProfileBag | Promise<ProfileBag>;
  addProfiles: (next: ProfileBag, expected: ProfileBag) => void | Promise<void>;
  disabled?: boolean;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  function exportProfiles() {
    setError('');
    setNotice('');
    try {
      downloadBackup(bag);
      setNotice('Named profile backup downloaded.');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'OpenFlight could not download the profile backup.');
    }
  }

  async function previewRestore() {
    if (!file || disabled || busy) return;
    setBusy(true);
    setPreview(null);
    setError('');
    setNotice('');
    try {
      if (file.size > MAX_BACKUP_BYTES) throw new Error('Choose a named profile backup up to 1 MiB.');
      const backup = parseNamedProfileBackup(await file.text());
      setPreview(buildPreview(backup, await readCurrentBag()));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'OpenFlight could not preview this backup.');
    } finally {
      setBusy(false);
    }
  }

  async function restoreProfiles() {
    if (!preview || disabled || busy) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const current = await readCurrentBag();
      const fresh = buildPreview(preview.backup, current);
      if (preview.baseline !== fresh.baseline) {
        setPreview(fresh);
        setNotice('Saved profiles changed. Review the updated preview before adding profiles.');
        return;
      }
      if (!fresh.plan.playersToAdd && !fresh.plan.clubsToAdd) return;
      await addProfiles(fresh.plan.next, current);
      setPreview(null);
      setNotice(`Added ${fresh.plan.playersToAdd} player profile(s) and ${fresh.plan.clubsToAdd} club profile(s).`);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'OpenFlight could not add these profiles.');
    } finally {
      setBusy(false);
    }
  }

  const locked = disabled || busy;
  const plan = preview?.plan;
  return (
    <details aria-label="Named profile backup and restore">
      <summary>Named profile backup and restore</summary>
      <p>
        Save named players and their camera-bound marker references to a local file. The backup does not include
        calibration attachments, guests, shot history, or camera recordings.
      </p>
      <button type="button" disabled={locked} onClick={exportProfiles}>
        Export named profiles
      </button>
      <label>
        Choose named profile backup
        <input
          type="file"
          accept="application/json,.json"
          disabled={locked}
          onChange={(event) => {
            setFile(event.currentTarget.files?.[0] ?? null);
            setPreview(null);
            setError('');
            setNotice('');
          }}
        />
      </label>
      <button type="button" disabled={!file || locked} onClick={() => void previewRestore()}>
        Preview profile restore
      </button>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {plan && (
        <section aria-label="Named profile restore preview">
          <p>
            Adds {plan.playersToAdd} player profile(s) and {plan.clubsToAdd} club profile(s); leaves {plan.unchanged}{' '}
            matching profile(s) unchanged. Existing profiles are never overwritten.
          </p>
          {plan.conflicts.length > 0 && (
            <>
              <p>{plan.conflicts.length} conflict(s) will be skipped.</p>
              <ul>
                {plan.conflicts.slice(0, 10).map(({ kind, id, cause }) => (
                  <li key={`${kind}:${id}`}>
                    {kind} {id}: {conflictReason[cause]}
                  </li>
                ))}
              </ul>
              {plan.conflicts.length > 10 && (
                <p>{plan.conflicts.length - 10} additional conflict(s) will be skipped.</p>
              )}
            </>
          )}
          <button
            type="button"
            disabled={locked || !(plan.playersToAdd || plan.clubsToAdd)}
            onClick={() => void restoreProfiles()}
          >
            Add profiles
          </button>
        </section>
      )}
    </details>
  );
}
