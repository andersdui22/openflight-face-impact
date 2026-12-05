export type CaptureFrameWindow = { pre_frames: number; post_frames: number };

export const defaultCaptureFrames = 20;
const savedWindowKey = 'openflight.face-impact.live-capture-window.v1';

export function validCaptureFrameWindow(value: unknown): value is CaptureFrameWindow {
  if (!value || typeof value !== 'object') return false;
  const { pre_frames, post_frames } = value as CaptureFrameWindow;
  return (
    Number.isInteger(pre_frames) &&
    pre_frames >= 7 &&
    pre_frames <= 120 &&
    Number.isInteger(post_frames) &&
    post_frames >= 3 &&
    post_frames <= 120
  );
}

export function readCaptureFrameWindow(): CaptureFrameWindow | undefined {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(savedWindowKey) ?? 'null');
    if (validCaptureFrameWindow(saved)) {
      return { pre_frames: saved.pre_frames, post_frames: saved.post_frames };
    }
  } catch {
    // A missing preference leaves the native-mode-aware backend default active.
  }
}

export function saveCaptureFrameWindow(value?: CaptureFrameWindow): boolean {
  try {
    if (value) {
      if (!validCaptureFrameWindow(value)) return false;
      localStorage.setItem(savedWindowKey, JSON.stringify(value));
    } else {
      localStorage.removeItem(savedWindowKey);
    }
    return true;
  } catch {
    return false;
  }
}

const diagnosticWindowKey = 'openflight.face-impact.diagnostic-window.v1';
export const diagnosticCapturePurposes = [
  'diagnostic',
  'checkerboard',
  'club_landmarks',
  'setup_reference',
  'golf_diagnostic',
] as const;
export type DiagnosticCapturePreference = {
  unit: 'frames' | 'ms';
  before: string;
  after: string;
  purpose: (typeof diagnosticCapturePurposes)[number];
};
export const defaultDiagnosticWindow: DiagnosticCapturePreference = {
  unit: 'frames',
  before: String(defaultCaptureFrames),
  after: String(defaultCaptureFrames),
  purpose: 'diagnostic',
};

export function validDiagnosticWindow(value: unknown): value is DiagnosticCapturePreference {
  if (!value || typeof value !== 'object') return false;
  const { unit, before, after, purpose } = value as DiagnosticCapturePreference;
  if (unit !== 'frames' && unit !== 'ms') return false;
  const maximum = unit === 'frames' ? 511 : 20_000;
  return (
    diagnosticCapturePurposes.includes(purpose) &&
    [before, after].every((v) => typeof v === 'string' && /^\d+$/.test(v) && Number(v) >= 1 && Number(v) <= maximum) &&
    (unit !== 'frames' || Number(before) + Number(after) <= 511)
  );
}

export function readDiagnosticWindow(): DiagnosticCapturePreference {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(diagnosticWindowKey) ?? 'null');
    if (validDiagnosticWindow(saved)) return saved;
  } catch {
    // Invalid browser preferences cannot prevent diagnostic capture.
  }
  return defaultDiagnosticWindow;
}

export function saveDiagnosticWindow(window: DiagnosticCapturePreference): boolean {
  if (!validDiagnosticWindow(window)) return false;
  try {
    localStorage.setItem(diagnosticWindowKey, JSON.stringify(window));
    return true;
  } catch {
    return false;
  }
}
