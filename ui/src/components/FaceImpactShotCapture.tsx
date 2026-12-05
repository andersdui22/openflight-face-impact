import { useEffect, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import { getServerOrigin } from '../utils/serverOrigin';

type CaptureStatus = {
  id?: string;
  state: string;
  countdown_remaining?: number;
  elapsed_seconds?: number;
  observed_fps?: number | null;
  error?: string | null;
};

/**
 * Primary shot controls on the dashboard. Recording and ZIP export use the
 * existing continuous-recording routes. The ZIP is camera evidence, not a
 * measured face-impact result.
 */
export function FaceImpactShotCapture({ visible = true }: { visible?: boolean }) {
  const [status, setStatus] = useState<CaptureStatus | null>(null);
  const [readyId, setReadyId] = useState<string | null>(null);
  const [frameCount, setFrameCount] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const active = ['countdown', 'recording', 'finalizing'].includes(status?.state ?? '');

  useEffect(() => {
    if (!visible) return;
    let stopped = false;
    async function poll() {
      try {
        const value = await (await setupRequest('continuous-status')).json();
        if (!stopped) setStatus(value.recording);
      } catch {
        if (!stopped) setStatus(null);
      }
    }
    void poll();
    const timer = window.setInterval(() => void poll(), 500);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [visible]);

  useEffect(() => {
    if (!visible || status?.state !== 'complete' || !status.id) return;
    const recordingId = status.id;
    let cancelled = false;
    void (async () => {
      try {
        const value = await (await setupRequest('continuous-open', { id: recordingId })).json();
        if (cancelled) return;
        setReadyId(recordingId);
        setFrameCount(Array.isArray(value.frames) ? value.frames.length : 0);
      } catch (failure) {
        if (!cancelled) setError(failure instanceof Error ? failure.message : 'Recording could not be opened');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [visible, status?.id, status?.state]);

  async function run(action: () => Promise<void>) {
    setError('');
    setBusy(true);
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Shot capture failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="impact-workspace__capture" aria-label="Record and export a shot">
      <button
        type="button"
        disabled={busy || active}
        onClick={() =>
          void run(async () => {
            setReadyId(null);
            setFrameCount(0);
            setStatus(await (await setupRequest('continuous-start', { seconds: 5, countdown: 3 })).json());
          })
        }
      >
        Record shot
      </button>
      <button
        type="button"
        disabled={busy || !readyId || frameCount < 1}
        onClick={() =>
          void run(async () => {
            const result = await (
              await setupRequest('continuous-export', { id: readyId, first: 0, last: frameCount - 1 })
            ).json();
            const anchor = document.createElement('a');
            anchor.href = `${getServerOrigin()}${result.download}`;
            anchor.download = '';
            anchor.click();
          })
        }
      >
        Export shot ZIP
      </button>
      <p>
        {status?.state === 'countdown' && `Starts in ${Math.ceil(status.countdown_remaining ?? 0)} s`}
        {status?.state === 'recording' && `REC · ${(status.elapsed_seconds ?? 0).toFixed(1)} s`}
        {status?.state === 'complete' && 'Clip ready. Export includes shot-metadata.json.'}
        {status?.state !== 'countdown' &&
          status?.state !== 'recording' &&
          status?.state !== 'complete' &&
          '5 s clip · 3 s countdown · ELP camera must already be running'}
        {status?.observed_fps != null && ` · ${status.observed_fps.toFixed(1)} FPS`}
      </p>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
