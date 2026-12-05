import { useEffect, useRef, useState } from 'react';
import { RealShotLiveImpact, type LiveImpact } from './RealShotLiveImpact';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { MetricProfile } from '../utils/realShotMetricHistory';
import type { ClubMarkerProfile } from './RealShotClubProfiles';

type LiveState = {
  state: string;
  confirmed_count: number;
  dropped_frames: number;
  error: string | null;
  metric_profile_error?: string | null;
  latest_shot: {
    departure_bracket_indexes: [number, number];
    failure_reason: string | null;
    live_metric?: LiveImpact;
  } | null;
};

const phase: Record<string, string> = {
  seeking: 'Waiting for a stationary ball',
  locked: 'Ball locked; ready for a shot',
  cooldown: 'Waiting to rearm',
  collecting: 'Collecting contact-window frames',
  analyzing: 'Analyzing shot',
  stopped: 'Automatic capture stopped',
  error: 'Automatic capture failed',
};

export function FaceImpactAutomaticShots({
  threshold,
  minimumArea,
  markerThreshold,
  club,
  profile,
  manualActive,
}: {
  threshold: number;
  minimumArea: number;
  markerThreshold: number;
  club: ClubMarkerProfile | null;
  profile: MetricProfile | null;
  manualActive: boolean;
}) {
  const [live, setLive] = useState<LiveState | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const generation = useRef(0);
  const running = Boolean(live && !['stopped', 'error'].includes(live.state));

  useEffect(() => {
    let closed = false;
    async function poll() {
      const current = generation.current;
      try {
        const response = await (await setupRequest('continuous-live-status')).json();
        if (!closed && current === generation.current) setLive(response.live);
      } catch {
        // The start/stop action reports connection errors. Do not clear the last committed status on a failed poll.
      }
    }
    void poll();
    const timer = window.setInterval(() => void poll(), 750);
    return () => {
      closed = true;
      window.clearInterval(timer);
    };
  }, []);

  async function change(start: boolean) {
    ++generation.current;
    setBusy(true);
    setError('');
    try {
      const response = await setupRequest(
        `continuous-live-${start ? 'start' : 'stop'}`,
        start
          ? {
              threshold,
              minimum_area: minimumArea,
              marker_threshold: markerThreshold,
              player_id: profile?.guest === false ? profile.playerId : undefined,
              player_label: profile?.guest === false && club?.live_metric_setup ? profile.playerName : undefined,
              club_id: profile?.clubId,
              club_profile: club ?? undefined,
            }
          : {}
      );
      const body = await response.json();
      ++generation.current;
      setLive(body.live);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Automatic camera capture unavailable');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Automatic shot registration">
      <h3>Automatic shot registration</h3>
      <p>
        {club
          ? `Selected live club: ${club.club}`
          : 'No compatible live club selected; shots will be registered without a club.'}
      </p>
      <p>Enable once to detect successive shots while the camera runs. Normal mode does not save raw frames.</p>
      <button type="button" disabled={busy || running || manualActive} onClick={() => void change(true)}>
        Enable automatic shots
      </button>{' '}
      <button type="button" disabled={busy || !running} onClick={() => void change(false)}>
        Stop automatic shots
      </button>
      {live && (
        <p role="status">
          {phase[live.state] ?? live.state} · {live.confirmed_count} saved · {live.dropped_frames} skipped by processing
        </p>
      )}
      {live?.metric_profile_error && (
        <p role="status">
          Live setup unavailable: {live.metric_profile_error}. Automatic shot registration remains available.
        </p>
      )}
      {live?.latest_shot && (
        <>
          <p>
            Last departure: {live.latest_shot.departure_bracket_indexes.join(' → ')}.
            {!live.latest_shot.live_metric && <> Physical impact withheld: {live.latest_shot.failure_reason}.</>}
          </p>
          {live.latest_shot.live_metric && <RealShotLiveImpact result={live.latest_shot.live_metric} />}
        </>
      )}
      {(error || live?.error) && <p role="alert">{error || live?.error}</p>}
    </section>
  );
}
