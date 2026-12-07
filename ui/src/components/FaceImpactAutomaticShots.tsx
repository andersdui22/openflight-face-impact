import { useEffect, useRef, useState } from 'react';
import { LiveImpactStage, type LivePlotView } from './LiveImpactStage';
import { useLiveImpactCohort, type LiveImpactCohortEvidence } from '../hooks/useLiveImpactCohort';
import { RealShotLiveImpact, type LiveImpact } from './RealShotLiveImpact';
import { SavedLiveContactEvidence, type SavedContactEvidence } from './SavedLiveContactEvidence';
import { LiveImpactWithheldNotice, type LiveSetupArea } from './LiveImpactWithheldNotice';
import { liveImpactBlockerExplanations } from '../utils/liveImpactBlockers';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { LiveDetectionSettings } from '../utils/liveDetectionSettings';
import {
  downloadLiveResultsCsv,
  downloadLiveDiagnosticBundle,
  downloadLiveRunDiagnostics,
  downloadLiveSessionBundle,
  downloadRecordingZip,
  downloadShotMetadata,
} from '../utils/faceImpactRecordingDownload';
import type { MetricProfile } from '../utils/realShotMetricHistory';
import type { ClubMarkerProfile, LiveClubCandidate } from './RealShotClubProfiles';

export type LiveCaptureWindow = { pre_frames: number; post_frames: number };

type LiveProcessingTiming = { samples: number; mean_ns: number | null; p95_ns: number | null; max_ns: number | null };
type LiveProcessingDiagnostics = {
  clock: 'process_monotonic_wall';
  detector_queue_peak: number;
  detector: LiveProcessingTiming;
  analysis_and_save: LiveProcessingTiming;
};
export type LiveInputDiagnostics = {
  offered_frames: number;
  queue_skipped_frames: number;
  observed_frames: number;
  repeated_luma_frames: number;
  comparable_sequence_pairs: number;
  unseen_delivery_numbers: number;
  driver_discontinuities: number;
  nonforward_sequences: number;
  interrupted_windows: number;
  overlapping_departures: number;
  processing?: LiveProcessingDiagnostics;
};

type LiveShot = LiveImpactCohortEvidence & {
  shot_id?: string;
  departure_bracket_indexes: [number, number];
  failure_reason: string | null;
  measurement_blockers?: string[];
  club_label?: string | null;
  live_metric?: LiveImpact;
  contact_evidence?: SavedContactEvidence;
  replay_recording_id?: string;
  replay_retention_error?: string;
};

type LiveState = {
  capture_window?: LiveCaptureWindow;
  detection_settings?: LiveDetectionSettings;
  input_diagnostics?: LiveInputDiagnostics;
  processing_diagnostics?: LiveProcessingDiagnostics;
  retain_original_clips?: boolean;
  retain_candidate_diagnostics?: boolean;
  candidate_diagnostic_count?: number;
  candidate_diagnostic_error?: string | null;
  state: string;
  registration_stage?: string;
  metric_profile_ready?: boolean;
  confirmed_count: number;
  supported_impact_count?: number;
  dropped_frames: number;
  analysis_backlog_rejections?: number;
  unconfirmed_ir_count?: number;
  unconfirmed_motion_count?: number;
  identical_luma_run?: number;
  error: string | null;
  metric_profile_error?: string | null;
  run_id?: string;
  player_id?: string | null;
  armed_club_id?: string | null;
  armed_club_label?: string | null;
  queued_club_id?: string | null;
  queued_club_label?: string | null;
  latest_shot: LiveShot | null;
  latest_eligible_shot?: LiveShot | null;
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

const registrationStage: Record<string, string> = {
  waiting_for_ball: 'Waiting for ball',
  waiting_for_camera_delivery_evidence: 'Waiting for continuous camera delivery before arming',
  ball_detected: 'Ball detected · checking stability',
  ball_size_unstable: 'Ball image size is changing · check lighting and reflections',
  ready_for_shot: 'Ball stable · ready for a shot',
  impact_candidate: 'Ball movement candidate · checking departure',
  collecting_departure_evidence: 'Ball motion confirmed · collecting evidence',
  processing: 'Checking and saving shot evidence',
  waiting_for_new_ball: 'Waiting for a new ball',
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
  visible = true,
  captureWindow,
  retentionLimit,
  diagnosticLimit,
  onChangeDiagnosticLimit,
  onDiagnosticStarted,
  onRetentionStarted,
  onChangeRetention,
  onOpenRecordings,
  onOpenHistory,
  onOpenReplay,
  onOpenSetup,
  onInputDiagnostics,
  desktop = false,
  artworkSide,
  onQuickClubTarget,
  onQuickPlayerTarget,
  resolveLiveClub,
  onRunningChange,
}: {
  threshold: number;
  minimumArea: number;
  markerThreshold: number;
  club: ClubMarkerProfile | null;
  profile: MetricProfile | null;
  manualActive: boolean;
  visible?: boolean;
  captureWindow?: LiveCaptureWindow;
  retentionLimit?: number;
  diagnosticLimit?: number;
  onChangeDiagnosticLimit?: (limit?: number) => void;
  onDiagnosticStarted?: () => void;
  onRetentionStarted?: () => void;
  onChangeRetention?: (limit?: number) => void;
  onOpenRecordings?: () => void;
  onOpenHistory?: () => void;
  onOpenReplay?: (recordingId: string) => void;
  onOpenSetup?: (area: LiveSetupArea) => void;
  onInputDiagnostics?: (value: LiveInputDiagnostics | undefined) => void;
  desktop?: boolean;
  artworkSide?: 'left' | 'right';
  onQuickClubTarget?: (element: HTMLDivElement | null) => void;
  onQuickPlayerTarget?: (element: HTMLDivElement | null) => void;
  resolveLiveClub?: (armedMarkerThreshold?: number) => Promise<(LiveClubCandidate & { adopt: () => void }) | null>;
  onRunningChange?: (running: boolean) => void;
}) {
  const [live, setLive] = useState<LiveState | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [view, setView] = useState<LivePlotView>('latest');
  const [reviewEstimates, setReviewEstimates] = useState(false);
  const [selectedStrike, setSelectedStrike] = useState('');
  const [clubNotice, setClubNotice] = useState('');
  const [exportingClip, setExportingClip] = useState(false);
  const [exportError, setExportError] = useState('');
  const [exportOriginals, setExportOriginals] = useState(false);
  const [candidateOriginalsRun, setCandidateOriginalsRun] = useState<string>();
  const generation = useRef(0);
  const running = Boolean(live && !['stopped', 'error'].includes(live.state));
  const latest = live?.latest_shot;
  const runId = live?.run_id;
  const replayId = latest?.replay_recording_id;
  const sessionId = latest?.session_id;
  const inputDiagnostics = live?.input_diagnostics;
  const unconfirmed = live?.unconfirmed_ir_count ?? 0;
  const missingMotion = live?.unconfirmed_motion_count ?? 0;
  const analysisRejected = live?.analysis_backlog_rejections ?? 0;
  const repeatedImages =
    !!live && (live.identical_luma_run ?? 0) >= 16 && ['seeking', 'locked', 'cooldown'].includes(live.state);
  const selectedPlayer = profile && !profile.guest ? profile.playerId : null;
  const samePlayer = live?.player_id === selectedPlayer;
  const queuedSelection = live?.queued_club_id ?? live?.armed_club_id;
  const canQueueClub = running && !!live?.run_id && !!profile && samePlayer && queuedSelection !== profile.clubId;
  const chosenClubId = profile?.clubId ?? null;
  const [displayChoice, setDisplayChoice] = useState({ chosenClubId, shotAtSelection: latest?.shot_id });
  const changingClub = displayChoice.chosenClubId !== chosenClubId;
  const shotAtSelection = changingClub ? latest?.shot_id : displayChoice.shotAtSelection;
  if (changingClub) setDisplayChoice({ chosenClubId, shotAtSelection });
  // A later backend result can reflect a queued or automatically recognized club.
  // Hide only the earlier shot that was on screen when the operator switched.
  const displayedShot =
    chosenClubId && latest?.club_id && latest.club_id !== chosenClubId && latest.shot_id === shotAtSelection
      ? null
      : latest;
  const impactShot =
    !displayedShot || (displayedShot.player_id && selectedPlayer && displayedShot.player_id !== selectedPlayer)
      ? null
      : live?.latest_eligible_shot === undefined
        ? displayedShot
        : live.latest_eligible_shot;
  const withheldShot =
    displayedShot &&
    !displayedShot.live_metric &&
    (!displayedShot.player_id || !selectedPlayer || displayedShot.player_id === selectedPlayer)
      ? displayedShot
      : null;
  const withheldReason = withheldShot
    ? (liveImpactBlockerExplanations(withheldShot.measurement_blockers)[0] ?? withheldShot.failure_reason)
    : null;
  const stageLabel =
    repeatedImages && live?.state === 'locked'
      ? 'Repeated camera image · waiting for new evidence'
      : live?.registration_stage
        ? registrationStage[live.registration_stage]
        : undefined;
  const earlierImpact = !!(impactShot?.live_metric && impactShot.shot_id !== displayedShot?.shot_id);
  const {
    group,
    pending: cohortPending,
    error: cohortError,
  } = useLiveImpactCohort(visible && reviewEstimates ? (view === 'points' ? 'shots' : view) : 'latest', impactShot);
  const cohort =
    group && group.plotted_estimates
      ? {
          count: group.count,
          points: group.plotted_estimates.points_xy_mm_newest_saved_first,
          truncated: group.plotted_estimates.truncated,
          review: group.plotted_estimates.review_targets,
          heatmap: group.heatmap,
        }
      : undefined;
  const strikeIndex = cohort?.review?.findIndex((item) => item.shot_id === selectedStrike) ?? -1;
  const reviewedStrike = strikeIndex >= 0 ? cohort?.review?.[strikeIndex] : undefined;

  async function exportEvidence(session: string) {
    setExportingClip(true);
    setExportError('');
    try {
      await downloadLiveSessionBundle(session, exportOriginals);
    } catch (failure) {
      setExportError(failure instanceof Error ? failure.message : 'Session evidence could not be exported.');
    } finally {
      setExportingClip(false);
    }
  }

  const catalogIllustration = profile?.catalogType?.replace('_', ' ');
  const plannedIllustration =
    catalogIllustration ??
    (club?.club.match(/\b(hybrid|\d+h)\b/i)
      ? club.club
      : (club?.live_metric_setup?.face_reference.family ?? club?.club ?? profile?.clubName));
  const armedSelectionDiffers =
    running && live?.armed_club_id !== undefined && live.armed_club_id !== (profile?.clubId ?? null);
  const illustration = displayedShot
    ? displayedShot.club_id === profile?.clubId
      ? (catalogIllustration ?? displayedShot.club_label ?? undefined)
      : (displayedShot.club_label ?? undefined)
    : armedSelectionDiffers && !profile
      ? (live?.armed_club_label ?? undefined)
      : plannedIllustration;
  const illustrationLabel = displayedShot
    ? `Last shot · ${displayedShot.club_label ?? 'club not assigned'}`
    : armedSelectionDiffers
      ? `Active club · ${live?.armed_club_label ?? 'not assigned'}`
      : (club?.club ?? profile?.clubName ?? 'Training club');

  useEffect(() => onRunningChange?.(running), [running, onRunningChange]);
  const processing = live?.processing_diagnostics;
  useEffect(() => {
    onInputDiagnostics?.(inputDiagnostics ? { ...inputDiagnostics, processing } : undefined);
  }, [inputDiagnostics, processing, onInputDiagnostics]);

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
    setClubNotice('');
    try {
      const resolved = start && club === null && profile === null ? await resolveLiveClub?.() : null;
      const chosenClub = resolved?.club ?? club;
      const chosenProfile = resolved?.profile ?? profile;
      const response = await setupRequest(
        `continuous-live-${start ? 'start' : 'stop'}`,
        start
          ? {
              threshold,
              minimum_area: minimumArea,
              marker_threshold: markerThreshold,
              capture_window: captureWindow,
              retention_limit_mib: retentionLimit,
              diagnostic_limit_mib: diagnosticLimit,
              player_id: chosenProfile?.guest === false ? chosenProfile.playerId : undefined,
              player_label:
                chosenProfile?.guest === false && chosenClub?.live_metric_setup ? chosenProfile.playerName : undefined,
              club_id: chosenProfile?.clubId,
              club_label: chosenProfile?.clubName,
              club_profile: chosenClub ?? undefined,
            }
          : {}
      );
      const body = await response.json();
      ++generation.current;
      setLive(body.live);
      if (start && retentionLimit !== undefined && body.live?.retain_original_clips) onRetentionStarted?.();
      if (start && diagnosticLimit !== undefined && body.live?.retain_candidate_diagnostics) onDiagnosticStarted?.();
      resolved?.adopt();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Automatic camera capture unavailable');
    } finally {
      setBusy(false);
    }
  }

  async function exportClip(recordingId: string) {
    setExportingClip(true);
    setExportError('');
    try {
      await downloadRecordingZip(recordingId);
    } catch (failure) {
      setExportError(failure instanceof Error ? failure.message : 'Original clip download failed');
    } finally {
      setExportingClip(false);
    }
  }

  async function exportSession(sessionId: string) {
    setExportingClip(true);
    setExportError('');
    try {
      await downloadLiveResultsCsv(sessionId);
    } catch (failure) {
      setExportError(failure instanceof Error ? failure.message : 'Session CSV download failed');
    } finally {
      setExportingClip(false);
    }
  }

  async function exportRunDiagnostics(runId: string) {
    setExportingClip(true);
    setExportError('');
    try {
      await downloadLiveRunDiagnostics(runId);
    } catch (failure) {
      setExportError(failure instanceof Error ? failure.message : 'Run diagnostics unavailable.');
    } finally {
      setExportingClip(false);
    }
  }

  async function exportDiagnosticBundle(run: string) {
    setExportingClip(true);
    setExportError('');
    try {
      await downloadLiveDiagnosticBundle(run, candidateOriginalsRun === run);
    } catch (failure) {
      setExportError(failure instanceof Error ? failure.message : 'Run diagnostic ZIP unavailable.');
    } finally {
      setExportingClip(false);
    }
  }

  async function queueClubForNextAddress(recognize = false) {
    const run = live?.run_id;
    if (!run || !running || busy || (!recognize && !canQueueClub)) return;
    ++generation.current;
    setBusy(true);
    setError('');
    setClubNotice('');
    try {
      const matched = recognize ? await resolveLiveClub?.(live.detection_settings?.marker_threshold) : null;
      if (recognize && !matched) {
        setClubNotice('No clear match from the current camera view. The active and queued clubs were kept.');
        return;
      }
      const selection = matched?.profile ?? profile;
      const nextClub = matched?.club ?? club;
      if (!selection) return;
      const player = selection.guest ? null : selection.playerId;
      if (player !== live.player_id) {
        setClubNotice('Stop automatic shots before changing player.');
        return;
      }
      if (recognize && selection.clubId === queuedSelection) {
        setClubNotice(`${selection.clubName} is already selected for the next ball.`);
        return;
      }
      const response = await setupRequest('continuous-live-next-club', {
        run_id: run,
        player_id: player,
        club_id: selection.clubId,
        club_label: selection.clubName,
        club_profile: nextClub ?? undefined,
      });
      const body = await response.json();
      ++generation.current;
      setLive(body.live);
      matched?.adopt();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The club could not be selected for the next ball.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Automatic shot registration" className={desktop ? 'impact-live-training' : undefined}>
      {desktop && (
        <LiveImpactStage
          family={illustration}
          clubLabel={illustrationLabel}
          handedness={artworkSide}
          latest={impactShot?.live_metric}
          runReadiness={
            live && stageLabel ? (
              <span aria-label="Live registration and calibration status">
                {latest && !running ? `Shot completed · ${stageLabel}` : stageLabel}
                {running &&
                  live.metric_profile_ready !== undefined &&
                  (live.metric_profile_ready ? ' · Reviewed setup attached' : ' · No compatible metric setup')}
                {unconfirmed + missingMotion + analysisRejected > 0 &&
                  ` · ${unconfirmed + missingMotion + analysisRejected} analyzed or queued candidates not saved`}
              </span>
            ) : undefined
          }
          earlierImpact={earlierImpact}
          latestWithheldReason={withheldReason}
          hasSavedShot={!!displayedShot}
          view={view}
          setView={setView}
          reviewEstimates={reviewEstimates}
          setReviewEstimates={setReviewEstimates}
          playerControl={<div ref={onQuickPlayerTarget} />}
          controls={
            <div className="live-stage__setup">
              <div ref={onQuickClubTarget} />
              {running && live?.run_id && resolveLiveClub && (
                <button
                  type="button"
                  disabled={busy}
                  aria-label="Find club for next ball"
                  onClick={() => void queueClubForNextAddress(true)}
                >
                  Find next club
                </button>
              )}
              <button
                type="button"
                className="live-stage__record"
                aria-label={running ? 'Stop automatic shots' : 'Enable automatic shots'}
                disabled={busy || (!running && manualActive)}
                onClick={() => void change(!running)}
              >
                {running ? 'Stop shots' : 'Start shots'}
              </button>
              {onOpenHistory && (
                <button type="button" onClick={onOpenHistory}>
                  Shot history
                </button>
              )}
              {onOpenRecordings && (
                <button type="button" onClick={onOpenRecordings}>
                  Replay &amp; recordings
                </button>
              )}
              {onChangeRetention && (
                <button
                  type="button"
                  disabled={running || busy}
                  aria-pressed={running ? !!live?.retain_original_clips : retentionLimit !== undefined}
                  onClick={() => onChangeRetention(retentionLimit === undefined ? 512 : undefined)}
                >
                  Keep original clips
                </button>
              )}
              {desktop && (
                <details
                  className="live-stage__export"
                  aria-label={latest ? 'Export latest shot' : runId ? 'Export run diagnostics' : 'Export data'}
                >
                  <summary>Export data</summary>
                  <div className="live-stage__export-menu">
                    {onChangeDiagnosticLimit && (
                      <button
                        type="button"
                        disabled={running || busy}
                        aria-pressed={running ? !!live?.retain_candidate_diagnostics : diagnosticLimit !== undefined}
                        title="Keep original frames and tracking decisions for accepted and rejected candidates in the next run."
                        onClick={() => onChangeDiagnosticLimit(diagnosticLimit === undefined ? 256 : undefined)}
                      >
                        Keep candidate originals
                      </button>
                    )}
                    {!runId && !latest && <p>No data from this run yet. Start shots or open Shot history.</p>}
                    {runId && (
                      <>
                        <button type="button" disabled={exportingClip} onClick={() => void exportRunDiagnostics(runId)}>
                          Download run diagnostics
                        </button>
                        {(Boolean(live?.candidate_diagnostic_count) || live?.retain_original_clips) && (
                          <label>
                            <input
                              type="checkbox"
                              checked={candidateOriginalsRun === runId}
                              onChange={(event) => setCandidateOriginalsRun(event.target.checked ? runId : undefined)}
                            />
                            Include retained shot and candidate originals
                          </label>
                        )}
                        <button
                          type="button"
                          disabled={exportingClip}
                          onClick={() => void exportDiagnosticBundle(runId)}
                        >
                          Download diagnostic ZIP
                        </button>
                      </>
                    )}
                    {latest && (
                      <>
                        <button type="button" onClick={() => downloadShotMetadata(latest)}>
                          Download latest shot metadata
                        </button>
                        {sessionId && (
                          <button type="button" disabled={exportingClip} onClick={() => void exportSession(sessionId)}>
                            Download current session CSV
                          </button>
                        )}
                        {sessionId && (
                          <>
                            <label>
                              <input
                                type="checkbox"
                                checked={exportOriginals}
                                onChange={(event) => setExportOriginals(event.target.checked)}
                              />
                              Include retained originals
                            </label>
                            <button
                              type="button"
                              disabled={exportingClip}
                              onClick={() => void exportEvidence(sessionId)}
                            >
                              Download current session evidence ZIP
                            </button>
                            {onOpenHistory && (
                              <button type="button" onClick={onOpenHistory}>
                                Choose shots in history
                              </button>
                            )}
                          </>
                        )}
                        {replayId ? (
                          <button type="button" disabled={exportingClip} onClick={() => void exportClip(replayId)}>
                            Download original clip ZIP
                          </button>
                        ) : (
                          <p>No original clip was kept. Turn on Keep original clips before the next start.</p>
                        )}
                      </>
                    )}
                    {exportError && <p role="alert">{exportError}</p>}
                  </div>
                </details>
              )}
            </div>
          }
          shotCount={live?.confirmed_count ?? 0}
          supportedImpactCount={live?.supported_impact_count ?? (live?.confirmed_count ? undefined : 0)}
          cohort={cohort}
          selectedStrikeIndex={strikeIndex}
          strikeControl={
            view === 'points' && cohort?.review?.length ? (
              <div className="live-stage__club-picker">
                <label>
                  Strike in this session{' '}
                  <select
                    aria-label="Strike in this session"
                    value={reviewedStrike?.shot_id ?? ''}
                    onChange={(event) => setSelectedStrike(event.target.value)}
                  >
                    <option value="">Select a strike</option>
                    {cohort.review.map((item, index) => (
                      <option key={item.shot_id} value={item.shot_id}>
                        {index === 0 ? 'Newest' : `#${index + 1}`} · {item.shot_id.slice(0, 8)}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  disabled={!onOpenReplay || !reviewedStrike?.replay_recording_id}
                  onClick={() => {
                    if (reviewedStrike?.replay_recording_id) onOpenReplay?.(reviewedStrike.replay_recording_id);
                  }}
                >
                  Replay selected strike
                </button>
                {reviewedStrike && !reviewedStrike.replay_recording_id && <span>No original clip was kept.</span>}
              </div>
            ) : undefined
          }
          cohortStatus={
            cohortPending
              ? 'Loading compatible saved strikes…'
              : (cohortError ?? 'No compatible saved impact data for this view.')
          }
        />
      )}
      <h3 className={desktop ? 'live-stage__sr-only' : undefined}>Automatic shot registration</h3>
      <div className={desktop ? 'live-stage__capture' : undefined}>
        <p>
          {club || profile
            ? `Selected training club: ${club?.club ?? profile?.clubName}${desktop && profile ? ` · ${profile.playerName}` : ''}`
            : 'No compatible training club selected.'}
        </p>
        {profile && !club && (
          <p>No matching marker calibration. Shots can be saved, but Face Impact will be withheld.</p>
        )}
        {running && live?.armed_club_label !== undefined && (
          <p>
            {live.armed_club_label
              ? `Automatic registration is using ${live.armed_club_label}.`
              : 'Automatic registration is active without a club.'}
            {live.queued_club_label && ` ${live.queued_club_label} is queued for the next fresh ball address.`}
            {live.run_id && profile && !samePlayer && ' Stop automatic shots before changing player.'}
          </p>
        )}
        {repeatedImages && (
          <p aria-label="Live image quality">
            The last camera images are identical. Check the original preview and lighting in Camera setup. Repeated
            images do not provide new ball or club observations.
          </p>
        )}
        {canQueueClub && (
          <button type="button" disabled={busy} onClick={() => void queueClubForNextAddress()}>
            Use selected club for next ball
          </button>
        )}
        {clubNotice && (
          <p aria-label="Next club recognition result" aria-live="polite">
            {clubNotice}
          </p>
        )}
        {!desktop && (
          <p>Enable once to detect successive shots while the camera runs. Normal mode does not save raw frames.</p>
        )}
        {!desktop && (
          <>
            <button type="button" disabled={busy || running || manualActive} onClick={() => void change(true)}>
              Enable automatic shots
            </button>{' '}
            <button type="button" disabled={busy || !running} onClick={() => void change(false)}>
              Stop automatic shots
            </button>
          </>
        )}
        {running && live?.retain_original_clips && <p>Original clip retention is on for this run.</p>}
        {live?.retain_candidate_diagnostics && (
          <p>Candidate diagnostic clips: {live.candidate_diagnostic_count ?? 0}</p>
        )}
        {live?.candidate_diagnostic_error && <p role="alert">{live.candidate_diagnostic_error}</p>}
        {running && live?.detection_settings && (
          <p aria-label="Active live detection settings">
            Live detector: ball {live.detection_settings.threshold}, minimum area {live.detection_settings.minimum_area}
            {' px²'}, markers {live.detection_settings.marker_threshold}.
          </p>
        )}
        {running && live?.capture_window && (
          <p aria-label="Active recording window">
            Window: {live.capture_window.pre_frames} before and {live.capture_window.post_frames} after confirmation.
          </p>
        )}
        {live && (
          <p role="status">
            {phase[live.state] ?? live.state} · {live.confirmed_count} saved · {live.dropped_frames} skipped by
            processing (live queue)
            {inputDiagnostics && inputDiagnostics.interrupted_windows > 0
              ? ` · ${inputDiagnostics.interrupted_windows} interrupted capture windows`
              : ''}
            {inputDiagnostics && inputDiagnostics.overlapping_departures > 0
              ? ` · ${inputDiagnostics.overlapping_departures} departures while the previous window was collecting`
              : ''}
            {analysisRejected > 0
              ? ` · ${analysisRejected} ${analysisRejected === 1 ? 'shot' : 'shots'} not saved because analysis was busy`
              : ''}
            {Number.isInteger(unconfirmed) && unconfirmed > 0
              ? ` · ${unconfirmed} faint ${unconfirmed === 1 ? 'event' : 'events'} not saved`
              : ''}
            {missingMotion > 0
              ? ` · ${missingMotion} unconfirmed ${missingMotion === 1 ? 'departure' : 'departures'} not saved`
              : ''}
          </p>
        )}
        {live?.metric_profile_error && (
          <p role="status">
            Live setup unavailable: {live.metric_profile_error}. Automatic shot registration remains available.
          </p>
        )}
        {live?.latest_shot && (
          <>
            {desktop && withheldShot && (
              <LiveImpactWithheldNotice
                key={withheldShot.shot_id}
                bracket={withheldShot.departure_bracket_indexes}
                reason={withheldShot.failure_reason}
                blockers={withheldShot.measurement_blockers}
                evidence={withheldShot.contact_evidence}
                clubAssigned={!!withheldShot.club_id}
                hasOriginal={!!withheldShot.replay_recording_id}
                onOpenSetup={onOpenSetup}
              />
            )}
            {(!desktop || displayedShot?.live_metric) && (
              <p>
                Last departure: {live.latest_shot.departure_bracket_indexes.join(' → ')}.
                {!live.latest_shot.live_metric && <> Physical impact withheld: {live.latest_shot.failure_reason}.</>}
              </p>
            )}
            {!desktop && latest?.contact_evidence?.intervening_frames && !latest.live_metric && (
              <SavedLiveContactEvidence evidence={latest.contact_evidence} bracket={latest.departure_bracket_indexes} />
            )}
            {replayId && onOpenReplay && (
              <button type="button" onClick={() => onOpenReplay(replayId)}>
                Replay latest original clip
              </button>
            )}
            {latest?.replay_retention_error && (
              <p role="alert">Original clip not saved: {latest.replay_retention_error}.</p>
            )}
            {!desktop && live.latest_shot.live_metric && <RealShotLiveImpact result={live.latest_shot.live_metric} />}
          </>
        )}
        {(error || live?.error) && <p role="alert">{error || live?.error}</p>}
      </div>
    </section>
  );
}
