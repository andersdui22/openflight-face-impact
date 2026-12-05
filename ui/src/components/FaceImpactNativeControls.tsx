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
type Readback = 'confirmed' | 'different' | 'unknown' | 'rejected';
type LiveResults = Record<string, Result & { readback: Readback }>;

const knownControls = [
  'exposure',
  'gain',
  'brightness',
  'contrast',
  'hue',
  'saturation',
  'sharpness',
  'gamma',
  'color_enable',
  'white_balance',
  'backlight_compensation',
  'anti_flicker',
  'low_light_compensation',
  'pan',
  'tilt',
  'roll',
  'zoom',
  'iris',
  'focus',
];
const controlName = (control: string) => control.replace(/_/g, ' ');

function readback(result: Result, actual?: Control): Readback {
  if (!result.accepted_by_driver) return 'rejected';
  if ('observed_as_requested' in result) {
    return result.observed_as_requested == null ? 'unknown' : result.observed_as_requested ? 'confirmed' : 'different';
  }
  if (!actual?.reported_mode) return 'unknown';
  if (result.requested_mode === 'auto') return actual.reported_mode === 'auto' ? 'confirmed' : 'different';
  if (actual.reported === null) return 'unknown';
  return actual.reported === result.requested && actual.reported_mode === 'manual' ? 'confirmed' : 'different';
}

function unavailableReason(row: Control | undefined, change: Change, hasAutoExposure: boolean) {
  if (!row) return 'not exposed by this driver';
  if (row.requires_exposure_auto && !hasAutoExposure) return 'requires driver-reported automatic exposure';
  if (change.mode === 'auto') return row.supports_auto ? null : 'automatic mode is not exposed';
  if (!row.supports_manual) return 'manual/default adjustment is not exposed';
  const value = change.mode === 'default' ? row.default : change.value;
  if (
    value === undefined ||
    !Number.isInteger(value) ||
    value < row.minimum ||
    value > row.maximum ||
    (row.step > 0 && (value - row.minimum) % row.step !== 0) ||
    (row.options && !Object.prototype.hasOwnProperty.call(row.options, value))
  ) {
    return 'value is outside the driver’s advertised options, range or step';
  }
  return null;
}

export function FaceImpactNativeControls({ identity }: { identity: string }) {
  const key = `openflight.native-camera-controls.${identity}`;
  const [inventory, setInventory] = useState<Reply['controls']>({});
  const [results, setResults] = useState<LiveResults>({});
  const [inventoryRead, setInventoryRead] = useState(false);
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
      setInventoryRead(true);
      const refreshed: LiveResults = Object.fromEntries(
        Object.entries(reply.results).map(([label, result]) => [
          label,
          { ...result, readback: readback(result, reply.controls[label]) },
        ])
      );
      setResults((previous) => ({ ...previous, ...refreshed }));
      setValues({});
      const report = [
        ['rejected', 'Driver rejected'],
        ['different', 'Driver accepted, but readback differs'],
        ['unknown', 'Driver accepted, but readback unavailable'],
      ].flatMap(([state, description]) => {
        const labels = Object.keys(refreshed).filter((label) => refreshed[label].readback === state);
        return labels.length ? [`${description}: ${labels.map(controlName).join(', ')}.`] : [];
      });
      setStatus(
        report.join(' ') ||
          (Object.keys(reply.controls).length ? 'Driver readback updated.' : 'Driver did not expose standard controls.')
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
      if (row.requires_exposure_auto && !autoExposure) continue;
      if (row.reported_mode === 'auto' && row.supports_auto) snapshot[label] = { mode: 'auto' };
      if (row.reported_mode === 'manual' && row.supports_manual && row.reported !== null) {
        snapshot[label] = { mode: 'manual', value: row.reported };
      }
    }
    if (Object.keys(snapshot).length) store({ ...saved, [name.trim()]: snapshot });
    else setStatus('Refresh driver values before saving.');
  }

  const profileName = name.trim();
  const autoExposure = inventory.exposure?.reported_mode === 'auto';
  const balanced = Object.fromEntries(
    ['brightness', 'gamma', 'contrast'].map((label) => [label, { mode: 'default' as const }])
  );
  const balancedChanges = Object.fromEntries(
    Object.entries(balanced).filter(([label, change]) => !unavailableReason(inventory[label], change, autoExposure))
  );
  const unavailable = knownControls.filter((label) => !inventory[label]);
  const selectedProfile = Object.prototype.hasOwnProperty.call(saved, profileName) ? saved[profileName] : null;
  const profileIssues =
    inventoryRead && selectedProfile
      ? Object.entries(selectedProfile).flatMap(([label, change]) => {
          const canUseAuto =
            autoExposure || (selectedProfile.exposure?.mode === 'auto' && inventory.exposure?.supports_auto);
          const reason = unavailableReason(inventory[label], change, Boolean(canUseAuto));
          return reason ? [`${controlName(label)}: ${reason}`] : [];
        })
      : [];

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
        <button type="button" disabled={busy || !Object.keys(inventory).length} onClick={() => void send({}, true)}>
          Restore Factory Defaults
        </button>
        <button
          type="button"
          disabled={busy || !inventory.exposure?.supports_auto}
          onClick={() => void send({ exposure: { mode: 'auto' } })}
        >
          Normal Vision
        </button>
        <button
          type="button"
          disabled={busy || !Object.keys(balancedChanges).length}
          onClick={() => void send(balancedChanges)}
        >
          Balanced Vision
        </button>
        <p>
          Normal Vision requests automatic exposure only. Use it for setup: a longer automatic exposure can increase
          motion blur or reduce image delivery rate.
          {inventoryRead && !inventory.exposure?.supports_auto && ' This driver does not expose automatic exposure.'}
        </p>
        <p>
          Factory Defaults uses reported numeric defaults where manual control is supported. Balanced Vision restores
          driver brightness, gamma and contrast without extending exposure or changing gain.
          {inventoryRead && Object.keys(balancedChanges).length !== Object.keys(balanced).length && (
            <>
              {' '}
              Not adjustable by Balanced Vision:{' '}
              {Object.keys(balanced)
                .filter((label) => !balancedChanges[label])
                .join(', ')}
              .
            </>
          )}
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
          disabled={busy || !selectedProfile || !inventoryRead || profileIssues.length > 0}
          onClick={() => {
            if (selectedProfile) void send(selectedProfile);
          }}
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
        {profileIssues.length > 0 && <p role="alert">Profile not applied. {profileIssues.join('; ')}.</p>}
        {inventoryRead && unavailable.length > 0 && (
          <details>
            <summary>Controls not exposed by this driver ({unavailable.length})</summary>
            <p>
              The current driver did not provide usable control information for:{' '}
              {unavailable.map(controlName).join(', ')}.
            </p>
          </details>
        )}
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
                {results[label].readback === 'confirmed' && ' · confirmed by readback at request'}
                {results[label].readback === 'different' && ' · requested value not confirmed by readback'}
                {results[label].readback === 'unknown' && ' · readback unavailable at request'}
              </p>
            )}
            {row.requires_exposure_auto && (
              <p>
                Changes require driver-reported automatic exposure. Low light compensation can reduce delivery rate.
              </p>
            )}
            {!row.supports_manual && !row.supports_auto && <p>Read only: the driver exposed no adjustment mode.</p>}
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
                    Boolean(unavailableReason(row, { mode: 'manual', value: Number(values[label]) }, autoExposure))
                  }
                  onClick={() => void send({ [label]: { mode: 'manual', value: Number(values[label]) } })}
                >
                  Apply value
                </button>
                <button
                  type="button"
                  disabled={busy || Boolean(unavailableReason(row, { mode: 'default' }, autoExposure))}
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
