import {
  defaultDiagnosticWindow,
  readDiagnosticWindow,
  saveDiagnosticWindow,
  validDiagnosticWindow,
  type DiagnosticCapturePreference,
} from '../utils/liveCaptureWindowPreference';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import { FaceImpactDesktopArea, type FaceImpactPage } from './FaceImpactDesktopArea';
import { FaceImpactNativeControls } from './FaceImpactNativeControls';
import { StaticReferenceCapture } from './StaticReferenceCapture';
import { FaceImpactOverheadCamera } from './FaceImpactOverheadCamera';
import { useEffect, useRef, useState } from 'react';
import type { PreviewState } from './FaceImpactCameraPreview';

const fixture = 'fixture:camera-setup-v1';
const storageKey = 'openflight.face-impact.camera-identity';
const restoreKey = `${storageKey}.restore.v1`;
const preferredOptOutKey = `${storageKey}.preferred-opt-out.v1`;
type Mode = {
  width: number;
  height: number;
  numerator: number;
  denominator: number;
  format: number;
  pixel_format: string;
};
const fpsLabel = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1, useGrouping: false });

function sameDevice(first: string | null | undefined, second: string | null | undefined) {
  return !!first && !!second && first.toLowerCase() === second.toLowerCase();
}

function modeKey(mode: Mode) {
  return [mode.width, mode.height, mode.numerator, mode.denominator, mode.format].join(':');
}

const cameraPresets = [
  { label: 'Face Impact – IR Tracking', width: 640, height: 480, fps: 210, exposure: '-6', gain: '100' },
  { label: '210 FPS – manual baseline', width: 640, height: 480, fps: 210, exposure: '-9', gain: '100' },
  { label: 'High Resolution', width: 1280, height: 800, fps: 120, exposure: '-9', gain: '100' },
  { label: 'High Speed Tracking', width: 320, height: 240, fps: 420, exposure: '-10', gain: '150' },
  { label: 'Ultra High Speed – Experimental', width: 160, height: 120, fps: 640, exposure: '-11', gain: '150' },
];

type SavedCameraSettings = {
  mode: string;
  exposureMode: string;
  exposure: string;
  gain: string;
  profileControls: boolean;
};

function userCameraProfileKey(identity: string, name: string) {
  return `${storageKey}.profile.${JSON.stringify([identity, name])}`;
}

function savedCameraSettings(identity: string, name?: string): SavedCameraSettings | null {
  try {
    const saved = JSON.parse(
      localStorage.getItem(name ? userCameraProfileKey(identity, name) : `${storageKey}.settings.${identity}`) ?? 'null'
    );
    if (
      saved &&
      typeof saved.mode === 'string' &&
      ['unchanged', 'auto', 'manual'].includes(saved.exposureMode) &&
      typeof saved.exposure === 'string' &&
      typeof saved.gain === 'string' &&
      typeof saved.profileControls === 'boolean'
    )
      return saved;
  } catch {
    // Invalid browser preferences cannot prevent camera setup.
  }
  return null;
}

type RestoreCamera = {
  identity: string;
  activate_physical: true;
  mode: Mode;
  exposure_mode: string;
  trace_payload: boolean;
  apply_proposed_profile: boolean;
  exposure: number | null;
  gain: number | null;
};

function restoreRequest(): RestoreCamera | null {
  try {
    const data = JSON.parse(localStorage.getItem(restoreKey) ?? 'null') as RestoreCamera | null;
    return data?.identity &&
      data.identity !== fixture &&
      data.identity === localStorage.getItem(storageKey) &&
      data.mode &&
      typeof data.mode.pixel_format === 'string'
      ? data
      : null;
  } catch {
    return null;
  }
}

type Device = { identity: string; name: string; status: string };
type CameraStartupPlan = { action: 'restore-selected'; request: RestoreCamera } | { action: 'restore-preferred-elp' };
type CameraStartupReply = {
  state?: 'preferred' | 'already-owned' | 'not-found' | 'ambiguous-device' | 'no-preferred-mode' | 'ambiguous-mode';
  device?: Device;
  mode?: Mode;
  already_owned?: boolean;
};

function cameraStartupPlan(): CameraStartupPlan | null {
  if (typeof window === 'undefined' || !window.openFlightDesktop?.backendAvailable) return null;
  const saved = restoreRequest();
  if (saved) return { action: 'restore-selected', request: saved };
  try {
    if (
      window.openFlightDesktop.preferredCameraStartup &&
      !localStorage.getItem(storageKey) &&
      !localStorage.getItem(preferredOptOutKey)
    )
      return { action: 'restore-preferred-elp' };
  } catch {
    // Missing storage cannot grant automatic device selection.
  }
  return null;
}

type IntervalStats = { min: number; max: number; median: number; stddev: number; p95: number; p99: number };
type ControlRange = {
  minimum: number;
  maximum: number;
  step: number;
  default: number;
  supports_auto: boolean;
  supports_manual: boolean;
};

export interface CameraDiagnostics {
  last_error?: string | null;
  reconnect_enabled?: boolean;
  requested?: { width: number; height: number; requested_fps: number } | null;
  negotiated?: { width: number | null; height: number | null; reported_fps: number | null } | null;
  delivered_size?: [number, number] | null;
  delivered_fps?: number | null;
  last_frame_age_ms?: number | null;
  frames_received?: number;
  timestamp_source?: string;
  identity?: { selected: string | null; opened: string | null; status: string; backend: string } | null;
  host_frame_intervals_ms?: { count: number; min: number; max: number; mean: number; stddev: number } | null;
  sample_timestamp_source?: string | null;
  native_mode?: Mode | null;
  exposure_mode?: { requested_mode: string; reported_mode: string | null } | null;
  latest_driver_sample?: {
    sample_time_100ns: number | null;
    sample_duration_100ns: number | null;
    discontinuity: boolean;
    delivery_sequence?: number | null;
  } | null;
  sensor_timestamp_available?: boolean;
  driver_controls?: Record<
    string,
    { requested: number | null; accepted_by_driver: boolean | null; reported: number | null }
  >;
  driver_ranges?: Record<string, ControlRange | null> | null;
  startup_preset_controls?: Record<string, { requested: number; reported: number | null; state: string }> | null;
  live_control_restore?: {
    state: 'restored' | 'partial' | 'unavailable' | 'different-mode';
    confirmed: string[];
    unconfirmed: string[];
  } | null;
  capture_diagnostics?: {
    luminance?: {
      mean: number;
      median: number;
      min: number;
      max: number;
      p95_minus_p05: number;
      histogram: number[];
      count: number;
    } | null;
    timing: Record<string, IntervalStats | number | null>;
    buffer: {
      history_frames: number;
      history_capacity: number;
      capture_capacity: number | null;
      history_evictions: number;
    };
    preview: { encodes: number; encode_wall_ms: number };
    processed_frames: number;
    received_frames: number | null;
    payload_window?: { frames: number; unique: number; repeated: number } | null;
    payload_host_cadence?: {
      frames: number;
      unique_payloads: number;
      host_window_ms: number;
      host_deliveries_per_second: number;
      new_payloads_per_second: number;
    } | null;
  } | null;
}

export function FaceImpactCameraSetup({
  diagnostics,
  previewState,
  page,
  backendGeneration = 0,
}: {
  diagnostics: CameraDiagnostics | null;
  previewState?: PreviewState;
  page?: FaceImpactPage;
  backendGeneration?: number;
}) {
  const [devices, setDevices] = useState<Device[]>([]);
  const [inventoryScanned, setInventoryScanned] = useState(false);
  const [identity, setIdentity] = useState(() =>
    typeof window === 'undefined' ? fixture : (window.localStorage.getItem(storageKey) ?? fixture)
  );
  const [modes, setModes] = useState<Mode[]>([]);
  const [nativeMode, setNativeMode] = useState('');
  const [activatePhysical, setActivatePhysical] = useState(false);
  const [applyProposedProfile, setApplyProposedProfile] = useState(false);
  const [customName, setCustomName] = useState('');
  const [presetIndex, setPresetIndex] = useState('0');
  const [tracePayload, setTracePayload] = useState(false);
  const [autoReconnect, setAutoReconnect] = useState(() => Boolean(restoreRequest()));
  const [exposureMode, setExposureMode] = useState('unchanged');
  const physicalSelected = identity !== fixture;
  const physicalRunning =
    diagnostics?.identity?.backend === 'media_foundation' && diagnostics.identity.status === 'handle_match';
  const [resolution, setResolution] = useState('320x200');
  const [fps, setFps] = useState('30');
  const [diagnosticWindow, setDiagnosticWindow] = useState(readDiagnosticWindow);
  const [diagnosticWindowNotSaved, setDiagnosticWindowNotSaved] = useState(false);
  const { unit: windowUnit, before: preFrames, after: postFrames, purpose } = diagnosticWindow;
  function changeDiagnosticWindow(next: DiagnosticCapturePreference) {
    setDiagnosticWindow(next);
    if (validDiagnosticWindow(next)) setDiagnosticWindowNotSaved(!saveDiagnosticWindow(next));
  }
  const [exposure, setExposure] = useState('');
  const [gain, setGain] = useState('');
  const [profile, setProfile] = useState<File | null>(null);
  const [clubEvidence, setClubEvidence] = useState<File | null>(null);
  const [revision, setRevision] = useState('');
  const [startupPlan] = useState(cameraStartupPlan);
  const [preferredRequest, setPreferredRequest] = useState<RestoreCamera | null>(null);
  const [requestedRestore, setRequestedRestore] = useState<Pick<RestoreCamera, 'identity' | 'mode'> | null>(null);
  const [busy, setBusy] = useState(startupPlan !== null);
  const [status, setStatus] = useState('');
  const [exportedFrames, setExportedFrames] = useState<string | null>(null);
  const [error, setError] = useState('');
  const selectedMode = modes.find((mode) => modeKey(mode) === nativeMode);
  const preset = cameraPresets[Number(presetIndex)];
  const presetMatches = modes.filter(
    (mode) =>
      mode.width === preset.width &&
      mode.height === preset.height &&
      mode.pixel_format === 'NV12' &&
      Math.abs(mode.numerator / mode.denominator - preset.fps) < 0.05
  );
  const highSpeedSelected = preset.label === 'High Speed Tracking';
  const matchingDevice = devices.find((device) => sameDevice(device.identity, identity));
  const discovered = !!matchingDevice;
  const selectedCameraDelivering =
    physicalRunning &&
    sameDevice(diagnostics?.identity?.opened, identity) &&
    !!diagnostics?.native_mode &&
    diagnostics.delivered_size?.[0] === diagnostics.native_mode.width &&
    diagnostics.delivered_size?.[1] === diagnostics.native_mode.height;
  const restoreConfirmed =
    requestedRestore &&
    selectedCameraDelivering &&
    sameDevice(diagnostics?.identity?.opened, requestedRestore.identity) &&
    !!diagnostics?.native_mode &&
    modeKey(diagnostics.native_mode) === modeKey(requestedRestore.mode);
  const restoreStatus = requestedRestore
    ? restoreConfirmed
      ? 'Saved camera connected. The selected native mode is delivering images.'
      : selectedCameraDelivering
        ? 'Camera is delivering images in a different mode. The saved mode is not active.'
        : physicalRunning
          ? 'A different camera is delivering images. The saved camera was not substituted.'
          : preferredRequest && sameDevice(preferredRequest.identity, requestedRestore.identity)
            ? 'Preferred ELP OV9281 requested. Waiting for the advertised 640 × 480 NV12 mode.'
            : 'Saved camera requested. Waiting for the same device and native mode.'
    : '';
  const shownStatus = status || restoreStatus;
  const capture = diagnostics?.capture_diagnostics;
  const ranges = physicalRunning ? diagnostics?.driver_ranges : null;
  const finite = (value?: number | null) => (value == null ? 'Unknown' : value.toFixed(1));

  const restoreTask = useRef<{
    generation: number;
    plan: CameraStartupPlan;
    request: Promise<CameraStartupReply>;
  } | null>(null);
  useEffect(() => {
    let active = true;
    // The first IPC snapshot identifies the backend the mount already used.
    // Only a *different* subsequently ready backend starts another request.
    if (restoreTask.current?.generation === 0 && backendGeneration > 0) {
      restoreTask.current.generation = backendGeneration;
    }
    if (restoreTask.current?.generation !== backendGeneration) {
      const plan = backendGeneration > 0 ? cameraStartupPlan() : startupPlan;
      if (!plan) return;
      const request = Promise.resolve().then(() => {
        if (active) setBusy(true);
        return setupRequest(plan.action, plan.action === 'restore-selected' ? plan.request : {}).then((response) =>
          response.json()
        );
      });
      restoreTask.current = { generation: backendGeneration, plan, request };
    }
    const task = restoreTask.current;
    void task.request
      .then(
        (result) => {
          if (!active) return;
          if (task.plan.action === 'restore-selected') {
            setRequestedRestore(task.plan.request);
            setStatus('');
          } else if (result.state === 'preferred' && result.device && result.mode) {
            setIdentity(result.device.identity);
            setDevices([result.device]);
            setModes([result.mode]);
            setNativeMode(modeKey(result.mode));
            setActivatePhysical(true);
            setAutoReconnect(true);
            setApplyProposedProfile(true);
            setExposureMode('manual');
            setExposure(cameraPresets[0].exposure);
            setGain(cameraPresets[0].gain);
            setPreferredRequest({
              identity: result.device.identity,
              mode: result.mode,
              activate_physical: true,
              exposure_mode: 'manual',
              apply_proposed_profile: true,
              trace_payload: false,
              exposure: Number(cameraPresets[0].exposure),
              gain: Number(cameraPresets[0].gain),
            });
            setRequestedRestore({ identity: result.device.identity, mode: result.mode });
            setStatus('');
          } else if (result.state === 'ambiguous-device' || result.state === 'ambiguous-mode') {
            setStatus('More than one preferred camera or mode matched. Use Scan Windows cameras to choose manually.');
          } else if (result.state !== 'already-owned') {
            setStatus('No unique preferred ELP camera mode found. Use Scan Windows cameras to choose manually.');
          }
        },
        (failure: unknown) => {
          if (active)
            setError(
              failure instanceof Error ? failure.message : 'Automatic camera setup failed. Use Scan Windows cameras.'
            );
        }
      )
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [startupPlan, backendGeneration]);

  useEffect(() => {
    if (
      !preferredRequest ||
      diagnostics?.identity?.status !== 'handle_match' ||
      !sameDevice(diagnostics.identity.opened, preferredRequest.identity) ||
      !diagnostics.native_mode ||
      modeKey(diagnostics.native_mode) !== modeKey(preferredRequest.mode) ||
      diagnostics.delivered_size?.[0] !== preferredRequest.mode.width ||
      diagnostics.delivered_size?.[1] !== preferredRequest.mode.height ||
      diagnostics.driver_controls?.exposure?.reported !== preferredRequest.exposure ||
      diagnostics.driver_controls?.gain?.reported !== preferredRequest.gain
    )
      return;
    try {
      // Remember only a delivering, verified match, never a request in flight.
      // An explicit choice or Stop made in the meantime takes precedence.
      if (localStorage.getItem(storageKey) || localStorage.getItem(preferredOptOutKey)) return;
      localStorage.setItem(restoreKey, JSON.stringify(preferredRequest));
      localStorage.setItem(storageKey, preferredRequest.identity);
    } catch {
      // The current camera still works if browser preferences cannot be written.
    }
  }, [diagnostics, preferredRequest]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError('');
    setStatus('');
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Camera setup failed');
    } finally {
      setBusy(false);
    }
  }

  const SetupContainer = page === undefined ? 'details' : 'section';
  const visible = page === undefined || ['camera', 'vision', 'calibration', 'diagnostics'].includes(page);
  const onPage = (...pages: FaceImpactPage[]) =>
    page === undefined || pages.includes(page) ? {} : { hidden: true, style: { display: 'none' } };
  const cameraOnly = onPage('camera');
  const visionOnly = onPage('vision');
  const diagnosticsOnly = onPage('diagnostics');
  const waitingForBackend = typeof window !== 'undefined' && window.openFlightDesktop?.backendAvailable === false;

  return (
    <SetupContainer className="impact-controls" aria-label="Face Impact camera setup" hidden={!visible}>
      {page === undefined && <summary>Camera setup and diagnostics</summary>}
      {(page === undefined || page === 'camera') && (
        <FaceImpactOverheadCamera
          primary={[identity, diagnostics?.identity?.selected, diagnostics?.identity?.opened]}
          primaryBusy={busy}
          hasCaptureOwner={diagnostics !== null}
          backendReady={!waitingForBackend}
        />
      )}
      <div {...cameraOnly}>
        <StaticReferenceCapture ownerActive={diagnostics !== null} active={page === undefined || page === 'camera'} />
      </div>
      {page === 'vision' && (
        <p>
          Choose the device and load its modes under Camera setup. Start or reconnect there to apply a saved profile.
        </p>
      )}
      <div className="impact-controls__fields">
        <button
          {...cameraOnly}
          disabled={busy || waitingForBackend}
          title={waitingForBackend ? 'Wait for the local backend before scanning' : undefined}
          onClick={() =>
            void run(async () => {
              const payload = await (await setupRequest('inventory')).json();
              setDevices(payload.devices);
              setInventoryScanned(true);
              setStatus(`${payload.devices.length} Windows camera device(s) found.`);
            })
          }
        >
          Scan Windows cameras
        </button>
        <label {...cameraOnly}>
          Camera identity
          <select
            value={identity}
            disabled={busy}
            onChange={(event) => {
              setIdentity(event.target.value);
              setRequestedRestore(null);
              setModes([]);
              setApplyProposedProfile(false);
              setNativeMode('');
              setAutoReconnect(false);
              localStorage.removeItem(restoreKey);
              localStorage.setItem(storageKey, event.target.value);
            }}
          >
            <option value={fixture}>Diagnostic fixture</option>
            {identity !== fixture && !discovered && (
              <option value={identity}>
                {selectedCameraDelivering
                  ? 'Saved device · connected'
                  : inventoryScanned
                    ? 'Saved device · not found by the latest scan'
                    : 'Saved device · not scanned'}
              </option>
            )}
            {devices.map((device) => (
              <option key={device.identity} value={device === matchingDevice ? identity : device.identity}>
                {device.name} · {device.status}
              </option>
            ))}
          </select>
        </label>
        {identity !== fixture && (
          <p {...cameraOnly}>Windows device identity: {identity}. Physical capture requires an exact handle match.</p>
        )}
        {physicalSelected ? (
          <>
            <button
              {...cameraOnly}
              disabled={busy || !discovered || physicalRunning || !activatePhysical}
              onClick={() =>
                void run(async () => {
                  const response = await (await setupRequest('modes', { identity, activate_physical: true })).json();
                  const advertised: Mode[] = response.modes;
                  const saved = !modes.length ? savedCameraSettings(identity) : null;
                  const nextMode =
                    advertised.find((mode) => modeKey(mode) === (saved?.mode ?? nativeMode)) ??
                    (modes.length || saved ? undefined : advertised[0]);
                  if (saved && nextMode) {
                    setExposureMode(saved.exposureMode);
                    setExposure(saved.exposure);
                    setGain(saved.gain);
                    setApplyProposedProfile(saved.profileControls);
                  }
                  setModes(advertised);
                  setNativeMode(nextMode ? modeKey(nextMode) : '');
                  setStatus(
                    saved && !nextMode
                      ? 'The saved mode is no longer advertised. Select a native mode.'
                      : response.modes.length
                        ? 'Advertised native modes loaded.'
                        : 'No supported native mode advertised.'
                  );
                })
              }
            >
              Load advertised modes
            </button>
            <label {...visionOnly}>
              Proposed camera profile
              <select value={presetIndex} onChange={(event) => setPresetIndex(event.target.value)}>
                {cameraPresets.map((preset, index) => (
                  <option key={preset.label} value={index}>
                    {preset.label}
                  </option>
                ))}
              </select>
            </label>
            <p {...visionOnly}>
              These are starter settings, not factory defaults. Restore driver defaults from the live controls once
              connected.
              {highSpeedSelected &&
                ' High Speed Tracking needs one matching advertised NV12 mode. Check actual delivery and exposure readback after starting.'}
              {highSpeedSelected &&
                modes.length > 0 &&
                presetMatches.length !== 1 &&
                ' No unique matching advertised mode; select a native mode manually.'}
            </p>
            <button
              {...visionOnly}
              type="button"
              disabled={busy || modes.length === 0 || (highSpeedSelected && presetMatches.length !== 1)}
              onClick={() =>
                void run(async () => {
                  if (presetMatches.length !== 1) {
                    throw new Error(
                      'This profile requires exactly one matching advertised NV12 mode. Select a native mode manually.'
                    );
                  }
                  setNativeMode(modeKey(presetMatches[0]));
                  setExposureMode('manual');
                  setExposure(preset.exposure);
                  setGain(preset.gain);
                  setApplyProposedProfile(true);
                  setStatus(
                    presetIndex === '0'
                      ? 'Provisional IR profile. Use IR illumination and check driver readback after start.'
                      : 'Profile proposed. Start or reconnect to apply controls and check driver readback and recording limits.'
                  );
                })
              }
            >
              Use profile values
            </button>
            <label {...visionOnly}>
              Custom camera profile name
              <input value={customName} maxLength={60} onChange={(event) => setCustomName(event.target.value)} />
            </label>
            <button
              {...visionOnly}
              type="button"
              disabled={busy || !selectedMode || !customName.trim()}
              onClick={() =>
                void run(async () => {
                  const profileName = customName.trim();
                  const profile = {
                    mode: nativeMode,
                    exposureMode,
                    exposure,
                    gain,
                    profileControls: applyProposedProfile,
                  };
                  localStorage.setItem(userCameraProfileKey(identity, profileName), JSON.stringify(profile));
                  setStatus(`Saved camera profile ${profileName} for this device.`);
                })
              }
            >
              Save custom profile
            </button>
            <button
              {...visionOnly}
              type="button"
              disabled={busy || !modes.length || !customName.trim()}
              onClick={() =>
                void run(async () => {
                  const saved = savedCameraSettings(identity, customName.trim());
                  if (!saved) throw new Error('No profile with that name is saved for this camera.');
                  if (!modes.some((mode) => modeKey(mode) === saved.mode)) {
                    throw new Error('The saved profile mode is no longer advertised by this camera.');
                  }
                  setNativeMode(saved.mode);
                  setExposureMode(saved.exposureMode);
                  setExposure(saved.exposure);
                  setGain(saved.gain);
                  setApplyProposedProfile(saved.profileControls);
                  setStatus('Custom settings loaded. Start or reconnect to apply them.');
                })
              }
            >
              Load custom profile
            </button>
            <label {...cameraOnly}>
              Advertised camera mode
              <select
                value={nativeMode}
                disabled={busy}
                onChange={(event) => {
                  setNativeMode(event.target.value);
                  setApplyProposedProfile(false);
                }}
              >
                <option value="">Select a native mode</option>
                {modes.map((mode) => (
                  <option key={modeKey(mode)} value={modeKey(mode)} title={`${mode.numerator}/${mode.denominator} FPS`}>
                    {mode.width} × {mode.height} · {fpsLabel.format(mode.numerator / mode.denominator)} FPS ·{' '}
                    {mode.pixel_format}
                  </option>
                ))}
              </select>
            </label>
            <label {...visionOnly}>
              Exposure mode{' '}
              <select
                value={exposureMode}
                onChange={(event) => {
                  setExposureMode(event.target.value);
                  setApplyProposedProfile(false);
                }}
              >
                <option value="unchanged">Leave driver unchanged</option>
                <option value="auto">Auto</option>
                <option value="manual">Manual</option>
              </select>
            </label>
            <label {...cameraOnly}>
              <input
                type="checkbox"
                checked={activatePhysical}
                onChange={(event) => setActivatePhysical(event.target.checked)}
              />{' '}
              Enable physical diagnostics
            </label>
            {window.openFlightDesktop?.backendAvailable && (
              <label {...cameraOnly}>
                <input
                  type="checkbox"
                  checked={autoReconnect}
                  onChange={(event) => {
                    setAutoReconnect(event.target.checked);
                    if (!event.target.checked) localStorage.removeItem(restoreKey);
                  }}
                />{' '}
                Remember this camera and reconnect automatically on the next start
              </label>
            )}
            <label {...cameraOnly}>
              <input
                type="checkbox"
                checked={tracePayload}
                onChange={(event) => setTracePayload(event.target.checked)}
              />
              Track unique and repeated native payloads on next start
            </label>
          </>
        ) : (
          <>
            <label {...cameraOnly}>
              Requested resolution{' '}
              <select value={resolution} onChange={(event) => setResolution(event.target.value)}>
                <option>320x200</option>
                <option>640x400</option>
              </select>
            </label>
            <label {...cameraOnly}>
              Requested FPS{' '}
              <select value={fps} onChange={(event) => setFps(event.target.value)}>
                <option>30</option>
                <option>60</option>
                <option>120</option>
              </select>
            </label>
          </>
        )}
        <label {...visionOnly}>
          Exposure (driver units){' '}
          <input
            type="number"
            min={ranges?.exposure?.minimum}
            max={ranges?.exposure?.maximum}
            step={ranges?.exposure?.step || 1}
            value={exposure}
            onChange={(event) => setExposure(event.target.value)}
          />
        </label>
        <label {...visionOnly}>
          Gain (driver units){' '}
          <input
            type="number"
            min={ranges?.gain?.minimum}
            max={ranges?.gain?.maximum}
            step={ranges?.gain?.step || 1}
            value={gain}
            onChange={(event) => setGain(event.target.value)}
          />
        </label>
        <button
          {...cameraOnly}
          disabled={busy || (physicalSelected && (!discovered || !activatePhysical || !selectedMode))}
          onClick={() =>
            void run(async () => {
              const [width, height] = resolution.split('x').map(Number);
              const requested = {
                identity,
                activate_physical: physicalSelected && activatePhysical,
                mode: physicalSelected ? selectedMode : undefined,
                exposure_mode: exposureMode,
                trace_payload: tracePayload,
                auto_reconnect: physicalSelected && autoReconnect,
                apply_proposed_profile: applyProposedProfile,
                width,
                height,
                fps: Number(fps),
                exposure: exposure === '' ? null : Number(exposure),
                gain: gain === '' ? null : Number(gain),
              };
              await setupRequest('start', requested);
              if (physicalSelected && selectedMode) {
                try {
                  localStorage.setItem(storageKey, identity);
                  if (autoReconnect) {
                    localStorage.removeItem(preferredOptOutKey);
                    localStorage.setItem(
                      restoreKey,
                      JSON.stringify({
                        ...requested,
                        mode: selectedMode,
                        activate_physical: true,
                      } satisfies RestoreCamera)
                    );
                  } else {
                    localStorage.removeItem(restoreKey);
                  }
                  localStorage.setItem(
                    `${storageKey}.settings.${identity}`,
                    JSON.stringify({
                      mode: modeKey(selectedMode),
                      exposureMode,
                      exposure,
                      gain,
                      profileControls: applyProposedProfile,
                    } satisfies SavedCameraSettings)
                  );
                } catch {
                  setStatus('Capture started. Browser storage could not save the requested settings.');
                  return;
                }
              }
              const restore = physicalSelected && autoReconnect && selectedMode;
              setRequestedRestore(restore ? { identity, mode: selectedMode } : null);
              setStatus(
                restore
                  ? ''
                  : physicalSelected
                    ? 'Physical diagnostic capture started or reconnected.'
                    : 'Diagnostic fixture started or reconnected.'
              );
            })
          }
        >
          {physicalSelected ? 'Start or reconnect physical camera' : 'Start or reconnect fixture'}
        </button>
        <button
          {...cameraOnly}
          disabled={busy}
          onClick={() =>
            void run(async () => {
              await setupRequest('stop');
              setAutoReconnect(false);
              setPreferredRequest(null);
              setRequestedRestore(null);
              try {
                localStorage.removeItem(restoreKey);
                localStorage.setItem(preferredOptOutKey, 'true');
              } catch {
                setStatus('Camera capture stopped. Browser storage could not save the startup preference.');
                return;
              }
              setStatus('Camera capture stopped.');
            })
          }
        >
          {physicalSelected ? 'Stop physical camera' : 'Stop fixture'}
        </button>
        <label {...diagnosticsOnly}>
          Recording window units
          <select
            value={windowUnit}
            onChange={(event) =>
              changeDiagnosticWindow({
                ...diagnosticWindow,
                unit: event.target.value === 'ms' ? 'ms' : 'frames',
              })
            }
          >
            <option value="frames">Frames</option>
            <option value="ms">Milliseconds (nominal)</option>
          </select>
        </label>
        <label {...diagnosticsOnly}>
          {windowUnit === 'frames' ? 'Frames before trigger' : 'Milliseconds before trigger'}
          <input
            type="number"
            min="1"
            max={windowUnit === 'frames' ? (capture?.buffer.capture_capacity ?? 512) - 1 : 20000}
            value={preFrames}
            onChange={(event) => changeDiagnosticWindow({ ...diagnosticWindow, before: event.target.value })}
          />
        </label>
        <label {...diagnosticsOnly}>
          {windowUnit === 'frames' ? 'Frames after trigger' : 'Milliseconds after trigger'}
          <input
            type="number"
            min="1"
            max={windowUnit === 'frames' ? (capture?.buffer.capture_capacity ?? 512) - 1 : 20000}
            value={postFrames}
            onChange={(event) => changeDiagnosticWindow({ ...diagnosticWindow, after: event.target.value })}
          />
        </label>
        {capture?.buffer.capture_capacity != null && (
          <p {...diagnosticsOnly}>Recording limit for this mode: {capture.buffer.capture_capacity} total frames.</p>
        )}
        {page !== undefined && (
          <p {...diagnosticsOnly}>
            The desktop export includes one trigger frame. That is the first delivered frame after the diagnostic
            request, not a verified sensor timestamp or a detected golf shot.
          </p>
        )}
        <label {...diagnosticsOnly}>
          Capture purpose
          <select
            value={purpose}
            onChange={(event) =>
              changeDiagnosticWindow({
                ...diagnosticWindow,
                purpose: event.target.value as DiagnosticCapturePreference['purpose'],
              })
            }
          >
            <option value="diagnostic">General diagnostics</option>
            <option value="checkerboard">Checkerboard reference</option>
            <option value="club_landmarks">Club landmark reference</option>
            <option value="setup_reference">Camera setup reference</option>
            <option value="golf_diagnostic">Golf swing diagnostic</option>
          </select>
        </label>
        <button
          {...diagnosticsOnly}
          type="button"
          onClick={() => changeDiagnosticWindow({ ...defaultDiagnosticWindow, purpose })}
        >
          Reset diagnostic window
        </button>
        {diagnosticWindowNotSaved && (
          <p {...diagnosticsOnly} role="status">
            The diagnostic window could not be saved.
          </p>
        )}
        <button
          {...diagnosticsOnly}
          disabled={
            busy ||
            !diagnostics?.delivered_size ||
            (physicalSelected && !physicalRunning) ||
            !validDiagnosticWindow(diagnosticWindow)
          }
          onClick={() =>
            void run(async () => {
              const windowSettings =
                windowUnit === 'frames'
                  ? { pre_frames: Number(preFrames), post_frames: Number(postFrames) }
                  : { pre_ms: Number(preFrames), post_ms: Number(postFrames) };
              const response = await setupRequest('record', {
                purpose,
                ...windowSettings,
                ...(page !== undefined ? { include_trigger_frame: true } : {}),
                preview_state: previewState,
              });
              const blob = await response.blob();
              setExportedFrames(response.headers.get('X-OpenFlight-Exported-Frames'));
              const url = URL.createObjectURL(blob);
              const link = document.createElement('a');
              link.href = url;
              link.download = 'face-impact-diagnostic.zip';
              link.click();
              window.setTimeout(() => URL.revokeObjectURL(url), 1000);
              setStatus('Diagnostic capture exported with host timing. Physical measurement unavailable.');
            })
          }
        >
          Record and export diagnostic
        </button>
      </div>
      <p {...onPage('camera', 'diagnostics')}>
        {physicalRunning
          ? 'Physical camera · diagnostic only'
          : diagnostics?.reconnect_enabled
            ? 'Waiting for selected camera and native mode'
            : diagnostics?.identity?.status === 'fixture_match'
              ? 'Diagnostic fixture'
              : 'Camera inactive'}
      </p>
      {diagnostics?.reconnect_enabled && !physicalRunning && diagnostics.last_error && (
        <p {...cameraOnly} role="alert">
          Camera not ready: {diagnostics.last_error}. Stop capture and use Scan Windows cameras to choose manually.
        </p>
      )}
      {physicalRunning && (
        <FaceImpactDesktopArea page={page} area="vision">
          {diagnostics?.live_control_restore && (
            <p aria-label="Camera setting recovery" aria-live="polite">
              {diagnostics.live_control_restore.confirmed.length > 0 &&
                `Restored and confirmed after reconnect: ${diagnostics.live_control_restore.confirmed.map((name) => name.replace(/_/g, ' ')).join(', ')}. `}
              {diagnostics.live_control_restore.state === 'different-mode'
                ? 'Live settings were not reapplied because the native camera mode changed.'
                : diagnostics.live_control_restore.unconfirmed.length > 0
                  ? `Not confirmed: ${diagnostics.live_control_restore.unconfirmed.map((name) => name.replace(/_/g, ' ')).join(', ')}. Read driver controls before training.`
                  : ''}
            </p>
          )}
          {diagnostics?.startup_preset_controls && (
            <details aria-label="IR profile startup readback">
              <summary>IR profile: requested and reported at startup</summary>
              <dl>
                {Object.entries(diagnostics.startup_preset_controls).map(([name, row]) => (
                  <div key={name}>
                    <dt>{name}</dt>
                    <dd>
                      Requested {row.requested} · reported {row.reported ?? 'unknown'} · {row.state.replace(/_/g, ' ')}
                    </dd>
                  </div>
                ))}
              </dl>
              <p>These are startup values. To change or read current values, use Live camera controls below.</p>
            </details>
          )}
          <FaceImpactNativeControls
            key={diagnostics?.identity?.opened ?? identity}
            identity={diagnostics?.identity?.opened ?? identity}
          />
        </FaceImpactDesktopArea>
      )}
      <dl {...diagnosticsOnly}>
        <dt>Capture backend / identity status</dt>
        <dd>
          {diagnostics?.identity
            ? `${diagnostics.identity.backend} · ${diagnostics.identity.status}`
            : 'Camera inactive'}
        </dd>
        <dt>Selected by capture / opened handle</dt>
        <dd>
          {diagnostics?.identity?.selected ?? 'Unknown'} / {diagnostics?.identity?.opened ?? 'Unknown'}
        </dd>
        <dt>Host interval mean / variation (ms)</dt>
        <dd>
          {finite(diagnostics?.host_frame_intervals_ms?.mean)} / {finite(diagnostics?.host_frame_intervals_ms?.stddev)}
        </dd>
        <dt>Driver sample timestamp source / sensor time</dt>
        <dd>
          {diagnostics?.sample_timestamp_source ?? 'Unavailable'} /{' '}
          {diagnostics?.sensor_timestamp_available ? 'Available' : 'Unknown'}
        </dd>
        <dt>Negotiated native pixel format / exposure mode</dt>
        <dd>
          {diagnostics?.native_mode?.pixel_format ?? 'Unknown'} /{' '}
          {diagnostics?.exposure_mode?.reported_mode ?? 'Unknown'}
        </dd>
        <dt>Driver sample time / duration (100 ns)</dt>
        <dd>
          {diagnostics?.latest_driver_sample?.sample_time_100ns ?? 'Unknown'} /{' '}
          {diagnostics?.latest_driver_sample?.sample_duration_100ns ?? 'Unknown'}
        </dd>
        <dt>Driver discontinuity / delivery sequence</dt>
        <dd>
          {diagnostics?.latest_driver_sample ? String(diagnostics.latest_driver_sample.discontinuity) : 'Unknown'} /{' '}
          {diagnostics?.latest_driver_sample?.delivery_sequence ?? 'Unknown'}
        </dd>
        <dt>Selected native frame rate</dt>
        <dd>
          {selectedMode
            ? `${selectedMode.numerator}/${selectedMode.denominator} FPS · ${selectedMode.pixel_format}`
            : 'Unknown'}
        </dd>
        <dt>Requested mode</dt>
        <dd>
          {diagnostics?.requested
            ? `${diagnostics.requested.width} × ${diagnostics.requested.height} @ ${fpsLabel.format(diagnostics.requested.requested_fps)} FPS`
            : 'Unknown'}
        </dd>
        <dt>Driver-reported mode</dt>
        <dd>
          {diagnostics?.negotiated
            ? `${diagnostics.negotiated.width ?? '?'} × ${diagnostics.negotiated.height ?? '?'} @ ${finite(diagnostics.negotiated.reported_fps)} FPS`
            : 'Unknown'}
        </dd>
        {diagnostics?.last_error && (
          <>
            <dt>Capture error</dt>
            <dd>{diagnostics.last_error}</dd>
          </>
        )}
        <dt>Delivered dimensions</dt>
        <dd>{diagnostics?.delivered_size?.join(' × ') ?? 'Unknown'}</dd>
        <dt>Observed delivery FPS / frame age (ms)</dt>
        <dd>
          {finite(diagnostics?.delivered_fps)} / {finite(diagnostics?.last_frame_age_ms)}
        </dd>
        <dt>Received / processed / last exported frames</dt>
        <dd>
          {capture?.received_frames ?? 'Unknown'} /{' '}
          {capture?.processed_frames ?? diagnostics?.frames_received ?? 'Unknown'} / {exportedFrames ?? 'Unknown'}
        </dd>
        <dt>Buffer occupancy / history evictions</dt>
        <dd>
          {capture
            ? `${capture.buffer.history_frames}/${capture.buffer.history_capacity} · ${capture.buffer.history_evictions}`
            : 'Unknown'}
        </dd>
        <dt>Dropped frames / discontinuities / equal sample timestamps</dt>
        <dd>
          Unknown / {(capture?.timing.discontinuities as number) ?? 'Unknown'} /{' '}
          {(capture?.timing.adjacent_equal_sample_timestamps as number) ?? 'Unknown'}
        </dd>
        <dt>Preview JPEG encodes / elapsed encoding time (ms)</dt>
        <dd>
          {capture?.preview.encodes ?? 'Unknown'} / {finite(capture?.preview.encode_wall_ms)}
        </dd>
        {Object.entries({
          host_arrival_ms: 'Host arrival',
          sample_timestamp_ms: 'Driver sample',
          native_callback_ms: 'Native callback',
          sample_duration_ms: 'Driver sample duration',
          callback_to_readout_ms: 'Callback to native readout',
          python_processing_ms: 'Python raster preparation',
        }).map(([key, label]) => {
          const stats = capture?.timing[key];
          return (
            <div key={key}>
              <dt>{label} (ms), min / median / max / SD / P95 / P99</dt>
              <dd>
                {stats && typeof stats === 'object'
                  ? [stats.min, stats.median, stats.max, stats.stddev, stats.p95, stats.p99].map(finite).join(' / ')
                  : 'Unknown'}
              </dd>
            </div>
          );
        })}
        <dt>Native payloads in rolling window (sampled / unique / repeated)</dt>
        <dd>
          {capture?.payload_window
            ? [capture.payload_window.frames, capture.payload_window.unique, capture.payload_window.repeated].join(
                ' / '
              )
            : 'Checksum tracing off or awaiting frames'}
        </dd>
        <dt>Host delivery / new raw payloads per second</dt>
        <dd>
          {capture?.payload_host_cadence
            ? `${finite(capture.payload_host_cadence.host_deliveries_per_second)} / ${finite(capture.payload_host_cadence.new_payloads_per_second)} · ${capture.payload_host_cadence.frames} traced frames over ${finite(capture.payload_host_cadence.host_window_ms)} ms. Raw payload bytes, not independent sensor exposures.`
            : 'Waiting for an uninterrupted window with checksum tracing.'}
        </dd>
        <dt>Timing quality</dt>
        <dd>
          {diagnostics?.timestamp_source ? 'Host arrival only · independent exposure timing unavailable' : 'Unknown'}
        </dd>
        {(['exposure', 'gain'] as const).map((name) => {
          const range = ranges?.[name];
          const control = diagnostics?.driver_controls?.[name];
          return (
            <div key={name}>
              <dt>{name} requested / driver accepted / readback (driver units)</dt>
              <dd>
                {control?.requested ?? 'Unknown'} /{' '}
                {control?.accepted_by_driver == null ? 'Unknown' : String(control.accepted_by_driver)} /{' '}
                {control?.reported ?? 'Unknown'}
              </dd>
              <dt>{name} range / step / auto / manual</dt>
              <dd>
                {range
                  ? `${range.minimum} to ${range.maximum} / ${range.step} / ${range.supports_auto} / ${range.supports_manual}`
                  : 'Unknown'}
              </dd>
            </div>
          );
        })}
      </dl>
      <div className="impact-controls__fields" {...onPage('calibration')}>
        <label>
          Offline optics profile{' '}
          <input
            type="file"
            accept=".json,application/json"
            onChange={(event) => setProfile(event.target.files?.[0] ?? null)}
          />
        </label>
        <label>
          Offline club and binding JSON
          <input
            type="file"
            accept=".json,application/json"
            onChange={(event) => setClubEvidence(event.target.files?.[0] ?? null)}
          />
        </label>
        <label>
          Expected profile revision <input value={revision} onChange={(event) => setRevision(event.target.value)} />
        </label>
        <button
          disabled={busy || !profile}
          onClick={() =>
            void run(async () => {
              if (!profile || profile.size + (clubEvidence?.size ?? 0) > 64 * 1024)
                throw new Error('Choose offline profile and binding files up to 64 KiB combined');
              const result = await (
                await setupRequest('profile', {
                  profile: await profile.text(),
                  expected_revision: revision,
                  club_evidence: await clubEvidence?.text(),
                })
              ).json();
              setStatus(
                `Offline calibration: ${result.status.state} · ${result.profile_revision} · Club binding: ${result.club_binding_status}`
              );
            })
          }
        >
          Inspect optics profile
        </button>
      </div>
      {shownStatus && (
        <p role="status" style={{ overflowWrap: 'anywhere' }}>
          {shownStatus}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
    </SetupContainer>
  );
}
