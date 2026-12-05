import { useEffect, useId, useRef, useState } from 'react';
import { CameraPreviewViewControls } from './CameraPreviewViewControls';
import { CameraPreviewQualityReview } from './CameraPreviewQualityReview';
import { CameraPreviewFilterProfiles } from './CameraPreviewFilterProfiles';
import type { FaceImpactPage } from './FaceImpactDesktopArea';
import { cameraPreviewViewQuery, defaultCameraPreviewView } from '../utils/cameraPreviewView';
import type { CameraDiagnostics } from './FaceImpactCameraSetup';
import { getServerOrigin } from '../utils/serverOrigin';

export type PreviewState = 'on' | 'paused' | 'off';

type CameraState = 'checking' | 'disabled' | 'starting' | 'running' | 'stopped' | 'error' | 'offline';

type CalibrationState =
  | 'not_calibrated'
  | 'mode_unknown'
  | 'mode_incompatible'
  | 'profile_invalid'
  | 'revision_invalid'
  | 'binding_incompatible'
  | 'evidence_invalid'
  | 'offline_profile_compatible';

interface CalibrationStatus {
  state: CalibrationState;
  physical_validation: false;
  evidence_kind: 'synthetic_offline' | null;
  fit_rms_px: number | null;
  validation_rms_px: number[] | null;
}

interface UsbStatus extends CameraDiagnostics {
  enabled: boolean;
  state: 'disabled' | 'starting' | 'running' | 'stopped' | 'error';
  last_error?: string | null;
  calibration?: CalibrationStatus;
}

function calibrationLabel(status: CalibrationStatus | null): string {
  switch (status?.state) {
    case 'offline_profile_compatible':
      return 'Offline calibration profile compatible · physical validation not performed';
    case 'mode_incompatible':
      return 'Calibration profile incompatible with camera mode';
    case 'profile_invalid':
      return 'Calibration profile invalid or unreadable';
    case 'revision_invalid':
      return 'Calibration revision missing or stale · not validated for measurements';
    case 'binding_incompatible':
      return 'Club model or calibration binding incompatible · not validated for measurements';
    case 'evidence_invalid':
      return 'Calibration or club evidence invalid · not validated for measurements';
    case 'mode_unknown':
      return 'Calibration profile loaded · camera mode not verified';
    default:
      return 'Camera not physically calibrated';
  }
}

export function FaceImpactCameraPreview({
  onDiagnostics,
  previewState = 'on',
  onPreviewState,
  page,
}: {
  onDiagnostics?: (value: CameraDiagnostics | null) => void;
  previewState?: PreviewState;
  onPreviewState?: (state: PreviewState) => void;
  page?: FaceImpactPage;
} = {}) {
  const origin = getServerOrigin();
  const [physical, setPhysical] = useState(false);
  const [state, setState] = useState<CameraState>('checking');
  const [error, setError] = useState<string | null>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const surface = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(1);
  const [actualPixels, setActualPixels] = useState(false);
  const [frameWidth, setFrameWidth] = useState<number>();
  const [fullscreenError, setFullscreenError] = useState(false);
  const canvas = useRef<HTMLCanvasElement>(null);
  const filterId = useId();
  const [rendering, setRendering] = useState('raw');
  const [frameView, setFrameView] = useState(defaultCameraPreviewView);
  const frameViewQuery = physical ? cameraPreviewViewQuery(frameView) : '';

  const [luminance, setLuminance] = useState<NonNullable<CameraDiagnostics['capture_diagnostics']>['luminance']>();
  const enhanced = rendering === 'enhanced';
  const [brightness, setBrightness] = useState(1.5);
  const [contrast, setContrast] = useState(1);
  const [gamma, setGamma] = useState(1);
  const automaticBrightness = luminance ? Math.max(1, Math.min(3, 100 / Math.max(1, luminance.mean))) : 1;
  const displayFilter =
    rendering === 'auto'
      ? `brightness(${automaticBrightness})`
      : enhanced
        ? `brightness(${brightness}) contrast(${contrast}) url("#${filterId}")`
        : undefined;
  const paused = previewState === 'paused';
  const [previewFailed, setPreviewFailed] = useState(false);
  const [frameKey, setFrameKey] = useState(0);
  const [calibration, setCalibration] = useState<CalibrationStatus | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let mounted = true;
    let physicalPreview = false;
    let requestInFlight = false;
    const check = async () => {
      if (requestInFlight) {
        return;
      }
      requestInFlight = true;
      try {
        const response = await fetch(`${origin}/api/camera/usb/status`, {
          signal: controller.signal,
          cache: 'no-store',
        });
        if (!response.ok) {
          throw new Error('Camera service unavailable');
        }
        const status = (await response.json()) as UsbStatus;
        if (!mounted) {
          return;
        }
        const nextState: CameraState = status.enabled ? status.state : 'disabled';
        setState(nextState);
        setPhysical((physicalPreview = nextState === 'running' && status.identity?.backend === 'media_foundation'));
        onDiagnostics?.(status.enabled ? status : null);
        setCalibration(status.calibration ?? null);
        setLuminance(status.capture_diagnostics?.luminance);
        setError(nextState === 'error' ? (status.last_error ?? 'Camera error') : null);
        setPreviewFailed(false);
        if (nextState === 'running') {
          setFrameKey((key) => key + 1);
        }
      } catch {
        if (mounted && !controller.signal.aborted) {
          setState('offline');
          physicalPreview = false;
          setPhysical(false);
          onDiagnostics?.(null);
          setCalibration(null);
          setLuminance(null);
          setError(null);
        }
      } finally {
        requestInFlight = false;
      }
    };
    void check();
    const timer = window.setInterval(() => void check(), 5000);
    const previewTimer = window.setInterval(() => {
      if (physicalPreview) setFrameKey((key) => key + 1);
    }, 500);
    return () => {
      mounted = false;
      window.clearInterval(previewTimer);
      controller.abort();
      window.clearInterval(timer);
    };
  }, [origin, onDiagnostics]);

  function updateView(value: typeof frameView) {
    setFrameView(value);
    setPreviewFailed(false);
  }

  async function toggleFullscreen() {
    setFullscreenError(false);
    try {
      if (document.fullscreenElement === surface.current) {
        await document.exitFullscreen();
      } else {
        await surface.current?.requestFullscreen();
      }
    } catch {
      setFullscreenError(true);
    }
  }

  const imageWidth = actualPixels && frameWidth ? `${frameWidth * zoom}px` : `${zoom * 100}%`;
  const frameStyle = {
    width: imageWidth,
    height: 'auto',
    ...((page === 'camera' || page === 'calibration') && !actualPixels && zoom === 1
      ? { maxHeight: '42vh', objectFit: 'contain' as const }
      : {}),
    filter: frameViewQuery ? undefined : displayFilter,
  };
  const showPreview =
    page === undefined || page === 'live' || page === 'camera' || page === 'vision' || page === 'calibration';
  const showControls = page === undefined || page === 'camera' || page === 'vision';
  const active = showPreview && state === 'running' && previewState === 'on' && !previewFailed;
  return (
    <div
      className="impact-workspace__empty impact-camera-view"
      aria-label="USB camera preview"
      ref={surface}
      hidden={!showPreview}
      style={!showPreview ? { display: 'none' } : undefined}
    >
      {state === 'running' && (
        <div
          className="impact-camera-view__toolbar"
          hidden={!showControls}
          style={!showControls ? { display: 'none' } : undefined}
        >
          <button type="button" onClick={() => void toggleFullscreen()}>
            Toggle fullscreen preview
          </button>
          <label>
            View scale
            <select
              value={actualPixels ? 'pixels' : 'fit'}
              onChange={(event) => {
                setActualPixels(event.target.value === 'pixels');
                setZoom(1);
                viewport.current?.scrollTo(0, 0);
              }}
            >
              <option value="fit">Fit to window</option>
              <option value="pixels">1:1 pixels</option>
            </select>
          </label>
          <label>
            Digital zoom
            <input
              type="range"
              min="1"
              max="4"
              step="0.25"
              value={zoom}
              onChange={(event) => setZoom(Number(event.target.value))}
            />
          </label>
          <button
            type="button"
            onClick={() => {
              setZoom(1);
              viewport.current?.scrollTo(0, 0);
            }}
          >
            Reset zoom
          </button>
        </div>
      )}
      {fullscreenError && <p role="status">Fullscreen is unavailable in this window.</p>}
      <div
        className={`impact-camera-view__viewport${!actualPixels && zoom === 1 ? ' impact-camera-view__viewport--fit' : ''}`}
        ref={viewport}
        tabIndex={active || paused ? 0 : undefined}
        aria-label="Camera image viewport"
      >
        {active ? (
          <img
            alt="Live USB camera preview — not calibrated or measured"
            src={`${origin}/api/camera/preview.jpg?frame=${frameKey}${frameViewQuery}`}
            onLoad={(event) => {
              setPreviewFailed(false);
              const image = event.currentTarget;
              setFrameWidth(image.naturalWidth);
              const target = canvas.current;
              if (target) {
                target.width = image.naturalWidth;
                target.height = image.naturalHeight;
                target.getContext('2d')?.drawImage(image, 0, 0);
              }
            }}
            onError={() => setPreviewFailed(true)}
            style={frameStyle}
          />
        ) : (
          <span>
            {state === 'running' && paused
              ? 'Preview paused · capture active'
              : state === 'running' && previewState === 'off'
                ? 'Preview off · capture active'
                : previewFailed
                  ? 'Camera preview unavailable'
                  : `Camera: ${state}`}
          </span>
        )}
        <canvas ref={canvas} hidden={!paused || state !== 'running'} style={frameStyle} />
      </div>
      {state === 'running' && onPreviewState && (
        <div hidden={!showControls}>
          <button type="button" onClick={() => onPreviewState(previewState === 'on' ? 'paused' : 'on')}>
            {previewState === 'on' ? 'Pause preview' : 'Resume preview'}
          </button>
          {previewState !== 'off' && (
            <button type="button" onClick={() => onPreviewState('off')}>
              Turn preview off
            </button>
          )}
        </div>
      )}
      {state === 'running' && (
        <details hidden={page !== undefined && page !== 'vision'}>
          <summary>Software preview controls</summary>
          {physical && (
            <>
              <CameraPreviewViewControls value={frameView} onChange={updateView} />
              <p>
                After changing driver settings, wait for new preview images before reviewing quality. Arrival after a
                driver command does not verify when the sensor exposed the image.
              </p>
              <CameraPreviewQualityReview origin={origin} value={frameView} onChange={updateView} />
              <CameraPreviewFilterProfiles value={frameView} onChange={updateView} />
            </>
          )}
          <label>
            Preview rendering
            <select value={rendering} onChange={(event) => setRendering(event.target.value)}>
              <option value="raw">Raw Preview</option>
              <option value="enhanced">Enhanced Preview</option>
              <option value="auto">Auto Brighten Preview</option>
            </select>
          </label>
          {(
            [
              ['Brightness', brightness, setBrightness],
              ['Contrast', contrast, setContrast],
              ['Gamma', gamma, setGamma],
            ] as const
          ).map(([label, value, update]) => (
            <label key={label}>
              Preview {label} {value.toFixed(1)}
              <input
                aria-label={`Preview ${label}`}
                type="range"
                min="0.5"
                max="3"
                step="0.1"
                value={value}
                onChange={(event) => update(Number(event.target.value))}
                disabled={!enhanced}
              />
            </label>
          ))}
          <button
            type="button"
            onClick={() => {
              setRendering('raw');
              setBrightness(1.5);
              setContrast(1);
              setGamma(1);
            }}
          >
            Reset Preview Settings
          </button>
        </details>
      )}
      <svg width="0" height="0" aria-hidden="true">
        <filter id={filterId} colorInterpolationFilters="sRGB">
          <feComponentTransfer>
            <feFuncR type="gamma" exponent={1 / gamma} />
            <feFuncG type="gamma" exponent={1 / gamma} />
            <feFuncB type="gamma" exponent={1 / gamma} />
          </feComponentTransfer>
        </filter>
      </svg>
      {state === 'running' && (
        <details hidden={page !== undefined && page !== 'vision'}>
          <summary>Source image quality</summary>
          {luminance ? (
            <>
              <p>
                Source luma codes, mean {luminance.mean.toFixed(1)} · median {luminance.median} · range {luminance.min}–
                {luminance.max} · contrast {luminance.p95_minus_p05.toFixed(1)}
              </p>
              <svg viewBox="0 0 160 45" width="160" height="45" role="img" aria-label="Source luminance histogram">
                {luminance.histogram.map((count, bin) => {
                  const height = (44 * count) / Math.max(1, ...luminance.histogram);
                  return <rect key={bin} x={bin * 10} y={45 - height} width="9" height={height} fill="currentColor" />;
                })}
              </svg>
              {luminance.mean < 32 && <p>Low source luminance. Try more light or adjust hardware gain.</p>}
              <small>Driver signal range unknown · setup diagnostics</small>
            </>
          ) : (
            <p>Image Quality Unknown</p>
          )}
        </details>
      )}
      {error && <span role="alert">{error}</span>}
      {physical && <small>Physical camera · diagnostic image</small>}
      <small>USB preview only · no impact measurement</small>
      <small aria-label="Camera calibration status">{calibrationLabel(calibration)}</small>
    </div>
  );
}
