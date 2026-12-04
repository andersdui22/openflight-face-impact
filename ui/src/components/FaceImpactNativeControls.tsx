import { useRef, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

type Control = {
  minimum: number;
  maximum: number;
  step: number;
  default: number;
  supports_auto: boolean;
  supports_manual: boolean;
  reported: number | null;
  reported_mode: string | null;
  options?: Record<number, string>;
  requires_exposure_auto?: boolean;
};
type Change = { mode: 'auto' | 'default' | 'manual'; value?: number };
type Changes = Record<string, Change>;
type Result = {
  requested: number;
  requested_mode: string;
  accepted_by_driver: boolean;
  observed_as_requested?: boolean | null;
};
type Reply = { controls: Record<string, Control>; results: Record<string, Result> };

export function FaceImpactNativeControls({ identity }: { identity: string }) {
  const key = `openflight.native-camera-controls.${identity}`;
  const [inventory, setInventory] = useState<Reply['controls']>({});
  const [results, setResults] = useState<Reply['results']>({});
  const [values, setValues] = useState<Record<string, string>>({});
  const [name, setName] = useState('');
  const [saved, setSaved] = useState<Record<string, Changes>>(() => {
    try {
      return Object.fromEntries(Object.entries(JSON.parse(localStorage.getItem(key) ?? '{}'))) as Record<
        string,
        Changes
      >;
    } catch {
      return {};
    }
  });
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const opened = useRef(false);

  async function send(changes: Changes = {}, restore_all = false) {
    setBusy(true);
    setStatus('');
    try {
      const response = await setupRequest('native-controls', { changes, restore_all });
      const reply: Reply = await response.json();
      setInventory(reply.controls);
      setResults((previous) => ({ ...previous, ...reply.results }));
      setValues({});
      const rejected = Object.entries(reply.results).filter(([, result]) => !result.accepted_by_driver);
      setStatus(
        rejected.length
          ? `Driver rejected: ${rejected.map(([label]) => label).join(', ')}.`
          : Object.keys(reply.controls).length
            ? 'Driver readback updated.'
            : 'Driver did not expose standard controls.'
      );
    } catch (error) {
      setStatus(error instanceof Error ? error.message : 'Camera controls unavailable');
    } finally {
      setBusy(false);
    }
  }

  function store(profiles: Record<string, Changes>) {
    try {
      localStorage.setItem(key, JSON.stringify(profiles));
      setSaved(profiles);
      setStatus('Saved camera profile list.');
    } catch {
      setStatus('The camera profile list could not be saved.');
    }
  }

  function save() {
    const snapshot: Changes = {};
    for (const [label, row] of Object.entries(inventory)) {
      if (row.reported_mode === 'auto' && row.supports_auto) snapshot[label] = { mode: 'auto' };
      if (row.reported_mode === 'manual' && row.supports_manual && row.reported !== null) {
        snapshot[label] = { mode: 'manual', value: row.reported };
      }
    }
    if (Object.keys(snapshot).length) store({ ...saved, [name.trim()]: snapshot });
    else setStatus('Refresh driver values before saving.');
  }

  const profileName = name.trim();
  const balanced = Object.fromEntries(
    ['brightness', 'gamma', 'contrast']
      .filter((label) => inventory[label]?.supports_manual)
      .map((label) => [label, { mode: 'default' as const }])
  );

  return (
    <details
      className="impact-controls"
      aria-label="Live driver controls"
      onToggle={(event) => {
        if (event.currentTarget.open && !opened.current) {
          opened.current = true;
          void send();
        }
      }}
    >
      <summary>Live camera controls and profiles</summary>
      <p>Changes apply without restarting the preview. Driver units are not measured exposure times.</p>
      <div className="impact-controls__fields">
        <button type="button" disabled={busy} onClick={() => void send()}>
          Read driver controls
        </button>
        <button type="button" disabled={busy} onClick={() => void send({}, true)}>
          Restore Factory Defaults
        </button>
        <button type="button" disabled={busy || !Object.keys(balanced).length} onClick={() => void send(balanced)}>
          Balanced Vision
        </button>
        <p>
          Factory Defaults uses reported numeric defaults where manual control is supported. Balanced Vision restores
          driver brightness, gamma and contrast without extending exposure or changing gain.
        </p>
        <label>
          Saved live profile
          <select
            value={Object.prototype.hasOwnProperty.call(saved, name) ? name : ''}
            onChange={(event) => setName(event.target.value)}
          >
            <option value="">Select a saved profile</option>
            {Object.keys(saved)
              .sort()
              .map((entry) => (
                <option key={entry}>{entry}</option>
              ))}
          </select>
        </label>
        <label>
          Live profile name <input value={name} maxLength={60} onChange={(event) => setName(event.target.value)} />
        </label>
        <button type="button" disabled={busy || !profileName || !Object.keys(inventory).length} onClick={save}>
          {Object.prototype.hasOwnProperty.call(saved, profileName) ? 'Update live profile' : 'Save live profile'}
        </button>
        <button
          type="button"
          disabled={busy || !Object.prototype.hasOwnProperty.call(saved, profileName)}
          onClick={() => void send(saved[profileName])}
        >
          Apply live profile
        </button>
        <button
          type="button"
          disabled={busy || !Object.prototype.hasOwnProperty.call(saved, profileName)}
          onClick={() => store(Object.fromEntries(Object.entries(saved).filter(([entry]) => entry !== profileName)))}
        >
          Delete live profile
        </button>
        {Object.entries(inventory).map(([label, row]) => (
          <fieldset key={label}>
            <legend>{label.replace(/_/g, ' ')}</legend>
            <p>
              Driver: {row.reported ?? 'Unknown'} ({row.reported_mode ?? 'mode unknown'}) · default {row.default} ·
              range {row.minimum} to {row.maximum} · step {row.step}
            </p>
            {results[label] && (
              <p>
                Requested {results[label].requested} ({results[label].requested_mode}) ·{' '}
                {results[label].accepted_by_driver ? 'accepted' : 'rejected'}
                {results[label].observed_as_requested === false && ' · requested value not confirmed by readback'}
              </p>
            )}
            {row.requires_exposure_auto && (
              <p>
                Changes require driver-reported automatic exposure. Low light compensation can reduce delivery rate.
              </p>
            )}
            {row.supports_manual && (
              <>
                <label>
                  Manual {label.replace(/_/g, ' ')}
                  {row.options ? (
                    <select
                      value={values[label] ?? String(row.reported)}
                      onChange={(event) => setValues({ ...values, [label]: event.target.value })}
                    >
                      {Object.entries(row.options).map(([code, title]) => (
                        <option key={code} value={code}>
                          {title}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="number"
                      min={row.minimum}
                      max={row.maximum}
                      step={row.step > 0 ? row.step : 'any'}
                      value={values[label] ?? row.reported ?? ''}
                      onChange={(event) => setValues({ ...values, [label]: event.target.value })}
                    />
                  )}
                </label>
                <button
                  type="button"
                  disabled={
                    busy ||
                    !values[label] ||
                    (row.requires_exposure_auto && inventory.exposure?.reported_mode !== 'auto')
                  }
                  onClick={() => void send({ [label]: { mode: 'manual', value: Number(values[label]) } })}
                >
                  Apply value
                </button>
                <button
                  type="button"
                  disabled={busy || (row.requires_exposure_auto && inventory.exposure?.reported_mode !== 'auto')}
                  onClick={() => void send({ [label]: { mode: 'default' } })}
                >
                  Reset this control
                </button>
              </>
            )}
            {row.supports_auto && (
              <button type="button" disabled={busy} onClick={() => void send({ [label]: { mode: 'auto' } })}>
                Use automatic
              </button>
            )}
          </fieldset>
        ))}
      </div>
      {status && <p role="status">{status}</p>}
    </details>
  );
}
