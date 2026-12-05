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
