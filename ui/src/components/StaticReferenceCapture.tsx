import { useEffect, useRef, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import './StaticReferenceCapture.css';

type Mode = {
  width: number;
  height: number;
  numerator: number;
  denominator: number;
  format: number;
  pixel_format: string;
};
type Device = { identity: string; name: string };
type Role = 'elp' | 'overhead';
type Frame = { ok: boolean; reasons: string[]; preview?: string; corners_px?: number[][] };
type Frames = Record<Role, Frame>;
type Pair = { reference_id: string; frames: Frames };
const roles: Role[] = ['elp', 'overhead'];
const labels = { elp: 'ELP OV9281', overhead: 'Overhead camera' };
const isElp = (id: string) => /vid_32e4&pid_9281/i.test(id);
const siteKey = 'openflight.face-impact.stationary-reference-site.v1';
function readSite(): [string, string] {
  try {
    const saved = JSON.parse(localStorage.getItem(siteKey) ?? 'null');
    if (Array.isArray(saved) && saved.length === 2 && saved.every((value) => typeof value === 'string'))
      return [saved[0], saved[1]];
  } catch {
    /* Missing setup preference is allowed. */
  }
  return ['', ''];
}
const modeLabel = (m: Mode) =>
  `${m.width} × ${m.height} · ${(m.numerator / m.denominator).toFixed(2)} FPS · ${m.pixel_format}`;
const model = (width: number, height: number) => `${width} × ${height}`;

export function StaticReferenceCapture({ ownerActive, active }: { ownerActive: boolean; active: boolean }) {
  const [open, setOpen] = useState(false);
  const [devices, setDevices] = useState<Device[]>([]);
  const [ids, setIds] = useState<Record<Role, string>>({ elp: '', overhead: '' });
  const [modes, setModes] = useState<Record<Role, Mode[]>>({ elp: [], overhead: [] });
  const [which, setWhich] = useState<Record<Role, string>>({ elp: '', overhead: '' });
  const [pairs, setPairs] = useState<Pair[]>([]);
  const [images, setImages] = useState<Frames>();
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [[height, distance], setSite] = useState(readSite);
  const [fixed, setFixed] = useState(false);
  const [sequential, setSequential] = useState(false);
  const [previewOn, setPreviewOn] = useState(false);
  const ready = roles.every((role) => ids[role] && which[role] !== '' && modes[role][Number(which[role])]);
  const previewTask = useRef<Promise<void> | null>(null);
  const operation = useRef(false);

  async function run(fn: () => Promise<void>) {
    if (operation.current) return;
    operation.current = true;
    setBusy(true);
    setError('');
    try {
      await previewTask.current;
      await fn();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Reference operation failed.');
    } finally {
      operation.current = false;
      setBusy(false);
    }
  }

  async function loadModes(role: Role, identity: string) {
    setIds((old) => ({ ...old, [role]: identity }));
    setModes((old) => ({ ...old, [role]: [] }));
    setWhich((old) => ({ ...old, [role]: '' }));
    setImages(undefined);
    if (!identity) return;
    const result = await (await setupRequest('modes', { identity, activate_physical: true })).json();
    const available: Mode[] = result.modes.filter(
      (m: Mode) => role !== 'elp' || (m.width === 640 && m.height === 480 && m.pixel_format === 'NV12')
    );
    setModes((old) => ({ ...old, [role]: available }));
    const preferred = available.findIndex((m) =>
      role === 'elp'
        ? Math.abs(m.numerator / m.denominator - 210) < 0.05
        : m.width === 1920 && m.height === 1080 && Math.abs(m.numerator / m.denominator - 30) < 0.05
    );
    setWhich((old) => ({ ...old, [role]: preferred >= 0 ? String(preferred) : available.length === 1 ? '0' : '' }));
  }

  function payload() {
    return {
      cameras: {
        elp: { identity: ids.elp, mode: modes.elp[Number(which.elp)] },
        overhead: { identity: ids.overhead, mode: modes.overhead[Number(which.overhead)] },
      },
      site: {
        ...(height ? { elp_height_from_floor_mm: Number(height) } : {}),
        ...(distance ? { elp_horizontal_distance_to_mat_center_mm: Number(distance) } : {}),
      },
      strategy: sequential ? 'sequential' : 'automatic',
    };
  }

  async function scan() {
    const result = await (await setupRequest('inventory')).json();
    const list: Device[] = result.devices;
    setDevices(list);
    const elp = list.filter((camera) => isElp(camera.identity));
    const overhead = list.filter((camera) => !isElp(camera.identity));
    setStatus(`Found ${elp.length} ELP and ${overhead.length} other camera(s).`);
    if (elp.length === 1) await loadModes('elp', elp[0].identity);
    if (overhead.length === 1) await loadModes('overhead', overhead[0].identity);
  }

  async function capture(reference_id?: string, role?: Role) {
    setStatus('Capturing. Keep the iPad still until both results appear.');
    const result = await (
      await setupRequest('static-reference-capture', {
        ...payload(),
        reference_id,
        role,
        stationary_confirmed: fixed,
      })
    ).json();
    try {
      localStorage.setItem(siteKey, JSON.stringify([height, distance]));
    } catch {
      /* ZIP still contains the values. */
    }
    setPairs((old) =>
      [...old.filter((pair) => pair.reference_id !== result.reference_id), result].sort((a, b) =>
        a.reference_id.localeCompare(b.reference_id)
      )
    );
    setImages(result.frames);
    setStatus(
      roles.every((side) => result.frames[side].ok)
        ? `${result.reference_id} saved. Move or tilt the iPad for the next pair.`
        : `${result.reference_id} needs attention. Retake only the failed view if the iPad has not moved.`
    );
  }

  const previewKey = ready && !ownerActive && open && active && previewOn ? JSON.stringify(payload()) : '';
  useEffect(() => {
    if (!previewKey) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    function tick() {
      if (cancelled) return;
      if (!operation.current && !previewTask.current) {
        previewTask.current = setupRequest('static-reference-capture', { ...JSON.parse(previewKey), preview: true })
          .then((response) => response.json())
          .then(
            (result) => {
              if (cancelled || operation.current) return;
              setImages(result.frames);
              setStatus(
                result.capture_method === 'sequential'
                  ? 'Preview uses sequential camera access.'
                  : 'Both native camera previews updated.'
              );
            },
            (error: unknown) => {
              if (!cancelled && !operation.current) {
                setError(error instanceof Error ? error.message : 'Preview failed.');
                setPreviewOn(false);
              }
            }
          )
          .finally(() => {
            previewTask.current = null;
          });
      }
      timer = setTimeout(tick, 1600);
    }
    tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [previewKey]);

  async function exportZip() {
    const blob = await (await setupRequest('static-reference-export')).blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'OpenFlight_Multikamera_Referencer.zip';
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 30000);
    setStatus('Reference ZIP downloaded.');
  }

  const capturable = ready && !ownerActive && !busy;
  return (
    <details
      className="static-reference-capture"
      aria-label="Stationary multicamera calibration"
      onToggle={(event) => {
        const expanded = event.currentTarget.open;
        setOpen(expanded);
        if (expanded)
          void run(async () => {
            const result = await (await setupRequest('static-reference-status')).json();
            if (result.cameras) {
              setIds({ elp: result.cameras.elp.identity, overhead: result.cameras.overhead.identity });
              setDevices(roles.map((role) => ({ identity: result.cameras[role].identity, name: labels[role] })));
              setModes({ elp: [result.cameras.elp.mode], overhead: [result.cameras.overhead.mode] });
              setWhich({ elp: '0', overhead: '0' });
              setSite([
                String(result.site?.elp_height_from_floor_mm ?? ''),
                String(result.site?.elp_horizontal_distance_to_mat_center_mm ?? ''),
              ]);
            }
            setPairs(
              Object.entries(result.pairs).map(([reference_id, pair]) => ({
                reference_id,
                ...(pair as Omit<Pair, 'reference_id'>),
              }))
            );
          });
      }}
    >
      <summary>Stationary multicamera calibration</summary>
      <p>
        Capture paired 9 × 6 checkerboard references. Keep both camera mounts and the mat fixed. This does not change
        saved optics or measure shots.
      </p>
      <ol>
        <li>Stop camera capture in Camera setup, then find both native camera modes below.</li>
        <li>Place or tilt the iPad so both cameras can see all corners. Keep it still during the capture.</li>
        <li>Take one pair per position. Export the ZIP before closing OpenFlight.</li>
      </ol>
      {ownerActive && <p role="status">Stop the existing camera capture before opening reference cameras.</p>}
      <button type="button" disabled={ownerActive || busy || pairs.length > 0} onClick={() => void run(scan)}>
        Find reference cameras
      </button>
      {roles.map((role) => (
        <fieldset key={role} disabled={ownerActive || busy || pairs.length > 0}>
          <legend>{labels[role]}</legend>
          <label>
            Device
            <select
              value={ids[role]}
              onChange={(event) => {
                const id = event.target.value;
                void run(() => loadModes(role, id));
              }}
            >
              <option value="">Select a camera</option>
              {devices
                .filter((device) => isElp(device.identity) === (role === 'elp'))
                .map((device) => (
                  <option key={device.identity} value={device.identity}>
                    {device.name}
                  </option>
                ))}
            </select>
          </label>
          <label>
            Original mode
            <select
              value={which[role]}
              onChange={(event) => setWhich((old) => ({ ...old, [role]: event.target.value }))}
            >
              <option value="">Select an advertised mode</option>
              {modes[role].map((mode, index) => (
                <option key={index} value={index}>
                  {modeLabel(mode)}
                </option>
              ))}
            </select>
          </label>
          {modes[role][Number(which[role])] && which[role] !== '' && (
            <small>
              {model(modes[role][Number(which[role])].width, modes[role][Number(which[role])].height)} native pixels
              saved
            </small>
          )}
        </fieldset>
      ))}
      <fieldset disabled={busy || pairs.length > 0}>
        <legend>Installation measurements (optional, saved locally)</legend>
        <label>
          ELP height above floor (mm)
          <input
            type="number"
            min="1"
            max="100000"
            value={height}
            onChange={(event) => setSite([event.target.value, distance])}
          />
        </label>
        <label>
          Horizontal distance to mat centre (mm)
          <input
            type="number"
            min="1"
            max="100000"
            value={distance}
            onChange={(event) => setSite([height, event.target.value])}
          />
        </label>
      </fieldset>
      <label>
        <input type="checkbox" checked={sequential} onChange={(event) => setSequential(event.target.checked)} />
        Use sequential access only
      </label>
      <button
        type="button"
        disabled={!capturable}
        aria-pressed={previewOn}
        onClick={() => setPreviewOn((value) => !value)}
      >
        {previewOn ? 'Pause reference previews' : 'Show refreshing camera previews'}
      </button>
      <div className="static-reference-capture__views">
        {roles.map((role) => (
          <figure key={role}>
            {images?.[role].preview && <img src={images[role].preview} alt={`${labels[role]} checkerboard preview`} />}
            <figcaption>
              {labels[role]}
              {images && ` • ${images[role].corners_px?.length ?? 0}/54 corners`}
            </figcaption>
          </figure>
        ))}
      </div>
      <label>
        <input type="checkbox" checked={fixed} onChange={(event) => setFixed(event.target.checked)} />I will keep the
        iPad still until both results appear.
      </label>
      <button
        type="button"
        disabled={!capturable || !fixed || pairs.length >= 24}
        onClick={() => void run(() => capture())}
      >
        Capture reference pair
      </button>
      {status && <p role="status">{status}</p>}
      {error && <p role="alert">{error}</p>}
      {pairs.map((pair) => (
        <section key={pair.reference_id} aria-label={pair.reference_id}>
          <strong>{pair.reference_id}</strong>
          {roles.map((role) => (
            <div key={role} className={pair.frames[role].ok ? 'reference-ok' : 'reference-failed'}>
              {labels[role]}: {pair.frames[role].ok ? 'Green • usable image' : 'Red • retake required'}
              {!pair.frames[role].ok && (
                <>
                  <span> {pair.frames[role].reasons.join(' ')}</span>
                  <button
                    type="button"
                    disabled={!capturable || !fixed}
                    onClick={() => {
                      if (
                        window.confirm(
                          'Retake only this view if the iPad has not moved since the other image. If it moved, choose Retake both views.'
                        )
                      ) {
                        void run(() => capture(pair.reference_id, role));
                      }
                    }}
                  >
                    Retake {labels[role]} only
                  </button>
                </>
              )}
            </div>
          ))}
          <button
            type="button"
            disabled={!capturable || !fixed}
            onClick={() => void run(() => capture(pair.reference_id))}
          >
            Retake both views
          </button>
        </section>
      ))}
      <button type="button" disabled={!pairs.length || busy} onClick={() => void run(exportZip)}>
        Export reference ZIP
      </button>
      <button
        type="button"
        disabled={!pairs.length || busy}
        onClick={() => {
          if (window.confirm('Start a new set? Export the existing reference ZIP first to keep it.'))
            void run(async () => {
              await setupRequest('static-reference-reset');
              setPairs([]);
              setImages(undefined);
            });
        }}
      >
        Start new reference set
      </button>
    </details>
  );
}
