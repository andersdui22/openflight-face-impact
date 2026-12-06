import { useEffect, useRef, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import { getServerOrigin } from '../utils/serverOrigin';

type Device = { identity: string; name: string };
type Mode = {
  width: number;
  height: number;
  numerator: number;
  denominator: number;
  format: number;
  pixel_format: string;
};
const key = 'openflight.face-impact.overhead-camera.v1';
const normalized = (identity: string) => identity.toLowerCase();
const windowsIdentity = (identity: unknown): identity is string =>
  typeof identity === 'string' && identity.startsWith('\\\\?\\') && identity.includes('#');

function isElp(identity: string) {
  const [bus, hardware] = normalized(identity).split('#');
  return bus === '\\\\?\\usb' && hardware?.split('&').includes('vid_32e4') && hardware.split('&').includes('pid_9281');
}

function modeKey(m: Mode) {
  return [m.width, m.height, m.numerator, m.denominator, m.format].join(':');
}

function modeRank(m: Mode) {
  const fps = m.numerator / m.denominator;
  if (m.width === 1920 && m.height === 1080 && Math.abs(fps - 30) < 0.05) return 1;
  if (m.width === 1280 && m.height === 720 && Math.abs(fps - 60) < 0.07) return 2;
  return 3;
}

function modeName(m: Mode) {
  const rate = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(m.numerator / m.denominator);
  return `${m.width} × ${m.height} · ${rate} FPS · ${m.pixel_format}`;
}

function isMode(value: unknown): value is Mode {
  if (!value || typeof value !== 'object') return false;
  const m = value as Mode;
  return (
    [m.width, m.height, m.numerator, m.denominator, m.format].every((v) => Number.isSafeInteger(v) && v > 0) &&
    ['NV12', 'YUY2', 'MJPG'].includes(m.pixel_format)
  );
}

type Preference = { identity: string; mode: Mode | null };
function readPreference(): Preference | null {
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? 'null');
    return value && windowsIdentity(value.identity) && !isElp(value.identity)
      ? { identity: value.identity, mode: isMode(value.mode) ? value.mode : null }
      : null;
  } catch {
    return null;
  }
}

export function FaceImpactOverheadCamera({
  primary,
  primaryBusy,
  hasCaptureOwner,
  backendReady,
}: {
  primary: readonly (string | null | undefined)[];
  primaryBusy: boolean;
  hasCaptureOwner: boolean;
  backendReady: boolean;
}) {
  const [preference, setPreference] = useState(readPreference);
  const [inventory, setInventory] = useState<Device[]>();
  const [listed, setListed] = useState<{ identity: string; modes: Mode[] }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const primaryIds = new Set(primary.filter(windowsIdentity).map(normalized));
  const knownPrimary = primaryIds.size > 0;
  const options = (inventory ?? []).filter((row) => !isElp(row.identity) && !primaryIds.has(normalized(row.identity)));
  const selected = options.find((row) => normalized(row.identity) === normalized(preference?.identity ?? ''));
  const modes = listed?.identity === selected?.identity ? listed?.modes : undefined;
  const eligibleIdentity =
    selected && knownPrimary && !primaryBusy && !hasCaptureOwner && backendReady ? selected.identity : undefined;
  const eligibleRef = useRef(eligibleIdentity);
  useEffect(() => {
    eligibleRef.current = eligibleIdentity;
    return () => {
      eligibleRef.current = undefined;
    };
  }, [eligibleIdentity]);

  function persist(value: Preference | null) {
    try {
      if (value) localStorage.setItem(key, JSON.stringify(value));
      else localStorage.removeItem(key);
      setPreference(value);
    } catch {
      setError('Could not save your overhead camera preference.');
    }
  }

  async function scan() {
    setBusy(true);
    setError('');
    setInventory(undefined);
    setListed(undefined);
    try {
      const payload = await (await setupRequest('inventory')).json();
      if (!Array.isArray(payload.devices)) throw new Error('Windows camera inventory unavailable.');
      setInventory(
        payload.devices.filter((row: Device) => row && windowsIdentity(row.identity) && typeof row.name === 'string')
      );
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Windows camera inventory unavailable.');
    } finally {
      setBusy(false);
    }
  }

  async function readModes() {
    if (!selected || eligibleIdentity !== selected.identity || busy) return;
    setBusy(true);
    setError('');
    setListed(undefined);
    try {
      // The authorized mode call briefly activates the selected source. Check again
      // before requesting it; the server enforces the same restriction under its lock.
      const owner = await fetch(`${getServerOrigin()}/api/camera/usb/status`, { cache: 'no-store' });
      const state = owner.ok ? await owner.json() : null;
      if (state?.enabled !== false || state.state !== 'disabled') {
        throw new Error('Advertised modes can only be read while capture is already idle.');
      }
      if (eligibleRef.current !== selected.identity) return;
      const payload = await (
        await setupRequest('modes', { identity: selected.identity, activate_physical: true })
      ).json();
      if (!Array.isArray(payload.modes)) throw new Error('No advertised camera modes returned.');
      const advertised = (payload.modes as unknown[]).filter(isMode).sort((a, b) => modeRank(a) - modeRank(b));
      setListed({ identity: selected.identity, modes: advertised });
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not load advertised overhead camera modes.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details aria-label="Optional overhead camera">
      <summary>Optional overhead camera</summary>
      <p>Save a separate camera for future static calibration. It is not streamed, recorded or used for Face Impact.</p>
      {!knownPrimary && (
        <p>Choose the primary physical camera first so it cannot be selected as the overhead camera.</p>
      )}
      <button type="button" disabled={busy || !backendReady} onClick={() => void scan()}>
        Scan for overhead camera
      </button>
      {knownPrimary && inventory && !options.length && <p role="status">No separate overhead camera was found.</p>}
      {knownPrimary && inventory && preference && !selected && (
        <p role="alert">Saved overhead camera is unavailable or conflicts with the primary camera.</p>
      )}
      {knownPrimary && !!options.length && (
        <label>
          Overhead camera{' '}
          <select
            value={selected?.identity ?? ''}
            disabled={busy}
            onChange={(event) => {
              setListed(undefined);
              setError('');
              persist(event.target.value ? { identity: event.target.value, mode: null } : null);
            }}
          >
            <option value="">None selected</option>
            {options.map((row) => (
              <option key={row.identity} value={row.identity}>
                {row.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {preference && (
        <div>
          <p>
            Saved overhead mode: {preference.mode ? modeName(preference.mode) : 'not selected'}. Not a measured frame
            rate.
          </p>
          <button type="button" disabled={busy} onClick={() => persist(null)}>
            Clear overhead preference
          </button>
        </div>
      )}
      {selected && knownPrimary && (
        <>
          <button
            type="button"
            disabled={busy || primaryBusy || hasCaptureOwner || !backendReady}
            onClick={() => void readModes()}
          >
            Read advertised overhead modes
          </button>
          {hasCaptureOwner && (
            <p>Mode discovery is deferred while capture is owned. The primary camera is not interrupted.</p>
          )}
        </>
      )}
      {selected &&
        modes &&
        (modes.length ? (
          <label>
            Advertised overhead mode{' '}
            <select
              value={
                modes.some((mode) => preference?.mode && modeKey(mode) === modeKey(preference.mode)) && preference?.mode
                  ? modeKey(preference.mode)
                  : ''
              }
              disabled={busy}
              onChange={(event) => {
                persist({
                  identity: selected.identity,
                  mode: modes.find((mode) => modeKey(mode) === event.target.value) ?? null,
                });
              }}
            >
              <option value="">Choose and save a mode</option>
              {modes.map((mode) => (
                <option key={modeKey(mode)} value={modeKey(mode)}>
                  {modeName(mode)}
                  {modeRank(mode) === 1 ? ' · preferred for static calibration' : ''}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <p>No supported mode was advertised.</p>
        ))}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
