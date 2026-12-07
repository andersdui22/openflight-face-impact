import { StaticReviewOpticsBackup } from './StaticReviewOpticsBackup';
import { readStaticReviewOptics, saveStaticReviewOptics, staticOpticsForRecording } from '../utils/staticReviewOptics';
import { chooseSavedOptics, sameOpticsCamera, savedOpticsCatalog } from '../utils/savedOpticsCatalog';
import { savedContactOptics } from '../utils/savedContactOptics';
import type { BoundStudioSole } from '../services/clubStudioMesh';
import { groundSoleClubBinding } from '../utils/groundSoleClubBinding';
import { currentScanCandidate, observeClubBag, readClubBag } from '../utils/realShotNamedClubStore';
import { useEffect, useMemo, useRef, useState } from 'react';
import { replayContactBrackets } from '../utils/replayContactBrackets';
import { opticalAddressProposal } from '../utils/opticalAddressProposal';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import { validLiveDetection, type LiveDetectionSettings } from '../utils/liveDetectionSettings';
import { downloadRecordingZip, uploadOriginalRecording } from '../utils/faceImpactRecordingDownload';
import {
  OfflineRealShotProfileBackup,
  RealShotClubProfiles,
  type ClubMarkerProfile,
  type LiveClubCandidates,
} from './RealShotClubProfiles';
import { RealShotOutcomeHistory } from './RealShotOutcomeHistory';
import { RealShotMetricReview } from './RealShotMetricReview';
import { RealShotContactEvidenceDraft } from './RealShotContactEvidenceDraft';
import { NativeReplayPartialRim, RealShotOpticalRimReview, type OpticalRimGuide } from './RealShotOpticalRimReview';
import { RealShotOpticalEdgeSupportReview } from './RealShotOpticalEdgeSupportReview';
import { RealShotGroundBoardReview, type ReviewedGroundBoard } from './RealShotGroundBoardReview';
import { RealShotGroundAddressReview, type GroundAddressInput } from './RealShotGroundAddressReview';
import { RealShotGroundSoleReview, type GroundSoleInput } from './RealShotGroundSoleReview';
import { RealShotGroundReplayReview } from './RealShotGroundReplayReview';
import { RecordedLumaWindowReview } from './RecordedLumaWindowReview';
import type { MetricProfile } from '../utils/realShotMetricHistory';
import { FaceImpactDesktopArea, type FaceImpactPage } from './FaceImpactDesktopArea';
import {
  FaceImpactAutomaticShots,
  type LiveCaptureWindow,
  type LiveInputDiagnostics,
} from './FaceImpactAutomaticShots';
import { RealShotMultiviewCalibration } from './RealShotMultiviewCalibration';
import { StaticCameraPairReview } from './StaticCameraPairReview';
import { CalibrationBackupPreview } from './CalibrationBackupPreview';
import { backupCameraKey } from '../utils/calibrationBackupPreview';
import { RealShotCalibration, type OpticsCandidate } from './RealShotCalibration';
import { RealShotTrackingSummary, type RealShotReport } from './RealShotTrackingSummary';
import type { LiveSetupArea } from './LiveImpactWithheldNotice';
import { replayProfileObservation } from '../utils/replayProfileDots';
import { ReplayImagePoseOverlay } from './ReplayImagePoseOverlay';
import { replayPlaybackStep, type ReplayPacing } from '../utils/replayPlaybackTiming';
import { savedDeparture, savedDepartureConfirmation } from '../utils/replayRecordedDeparture';

interface RecordingStatus {
  id?: string;
  state: string;
  received: number;
  written: number;
  queue_depth: number;
  queue_capacity: number;
  rejected: number;
  unwritten?: number | null;
  error?: string | null;
  elapsed_seconds: number;
  capture_purpose?: string;
  intentionally_unsampled?: number;
  countdown_remaining: number;
  estimated_bytes: number;
  free_bytes_at_start: number;
  observed_fps?: number | null;
}

type Frame = {
  sha256?: string;
  original_export_frame_index?: number;
  index: number;
  host_timestamp_ns: number;
  driver_sample: {
    discontinuity?: boolean;
    delivery_sequence?: number | null;
    sample_time_100ns?: number | null;
    native_callback_qpc_ticks?: number | null;
    qpc_frequency_hz?: number | null;
  } | null;
};

const candidateReviewLabels = { true_hit: 'Real shot', false_trigger: 'False trigger', uncertain: 'Uncertain' };
const candidateDecisions = { accepted: 'Accepted', rejected: 'Rejected', not_analyzed: 'Not analyzed' };
type CandidateClassification = keyof typeof candidateReviewLabels;

type Recording = {
  id: string;
  frames: Frame[];
  state: string;
  source?: string;
  capture_purpose?: string;
  mode: ClubMarkerProfile['mode'];
  identity?: { opened?: string; backend?: string };
  automatic_shot?: {
    replay_departure_bracket_indexes?: [number, number];
    replay_confirmation_frame_index?: number;
    detection_settings?: unknown;
    club_id?: string | null;
    replay_calibration_revision?: string | null;
    calibration_id?: string | null;
  };
  import_provenance?: { original_first_index: number; original_last_index: number };
  candidate_diagnostic?: { decision: keyof typeof candidateDecisions; reason: string };
  candidate_review?: { classification: CandidateClassification } | null;
};

type Observation = {
  index: number;
  ball: { x: number; y: number; radius: number; shape_score: number } | null;
  state: string;
  marker_tracking?: {
    status: string;
    residual_px: number | null;
    margin_px: number | null;
    tracks: { id: string; state: string; observed: boolean; position_px: [number, number] | null }[];
  };
  marker_candidates: [number, number][] | null;
  marker_shapes?: { area_px2: number; elongation: number | null; peak_luma: number }[];
  duplicate_of_index: number | null;
  payload_sha256?: string;
  delivery_sequence_delta: number | null;
  host_timestamp_ns: number;
  driver_sample_time_100ns: number | null;
  native_callback_qpc_ticks: number | null;
};
type Analysis = {
  recording_id?: string;
  frames: Observation[];
  unique_payloads: number;
  repeated_payloads: number;
  indexed: number;
  threshold: number;
  minimum_area: number;
  expected_markers: number;
  marker_tracking: { threshold: number; reference: { revision: string; evidence_class: string } | null };
  departure_candidate_index: number | null;
  real_shot_tracking?: RealShotReport;
};

export function FaceImpactContinuousRecording({
  liveCamera,
  backupCameraReady,
  page,
  artworkSide,
  studioSole,
  captureWindow,
  liveDetection,
  retentionLimit,
  diagnosticLimit,
  onChangeDiagnosticLimit,
  onDiagnosticStarted,
  onRetentionStarted,
  onChangeRetention,
  onOpenHistory,
  onOpenSavedReplay,
  onOpenSetup,
  onInputDiagnostics,
  onRemoveStudioSole,
}: {
  liveCamera?: { identity: string; mode: ClubMarkerProfile['mode'] };
  backupCameraReady?: boolean;
  page?: FaceImpactPage;
  artworkSide?: 'left' | 'right';
  studioSole?: BoundStudioSole;
  captureWindow?: LiveCaptureWindow;
  liveDetection?: LiveDetectionSettings;
  retentionLimit?: number;
  diagnosticLimit?: number;
  onChangeDiagnosticLimit?: (limit?: number) => void;
  onDiagnosticStarted?: () => void;
  onRetentionStarted?: () => void;
  onChangeRetention?: (limit?: number) => void;
  onOpenHistory?: () => void;
  onOpenSavedReplay?: () => void;
  onOpenSetup?: (area: LiveSetupArea) => void;
  onInputDiagnostics?: (value: LiveInputDiagnostics | undefined) => void;
  onRemoveStudioSole?: () => void;
}) {
  const [legacyExpanded, setExpanded] = useState(false);
  const [quickClubTarget, setQuickClubTarget] = useState<HTMLDivElement | null>(null);
  const [quickPlayerTarget, setQuickPlayerTarget] = useState<HTMLDivElement | null>(null);
  const liveCandidates = useRef<LiveClubCandidates | null>(null);
  const liveSelectionRevision = useRef(0);
  const desktop = page !== undefined;
  const expanded = desktop || legacyExpanded;
  const replayHidden = desktop && page !== 'replay';
  const autoOpened = useRef<string | null>(null);
  const openVersion = useRef(0);
  const [seconds, setSeconds] = useState(5);
  const [countdown, setCountdown] = useState(3);
  const [status, setStatus] = useState<RecordingStatus | null>(null);
  const [recordings, setRecordings] = useState<string[]>([]);
  const [selected, setSelected] = useState('');
  const [recording, setRecording] = useState<Recording | null>(null);
  const [originalUpload, setOriginalUpload] = useState<File | null>(null);
  const [importNotice, setImportNotice] = useState('');
  const [index, setIndex] = useState(0);
  const [lastMarkerCandidate, setLastMarkerCandidate] = useState<{
    raw: string;
    identity: string;
    mode: ClubMarkerProfile['mode'];
  } | null>(null);
  const [lastOptics, setLastOptics] = useState<OpticsCandidate | null>(null);
  const [backupOptics, setBackupOptics] = useState<{ candidate: OpticsCandidate; cameraKey: string } | null>(null);
  const rescueCamera = backupCameraReady ? liveCamera : undefined;
  const rescueCameraKey = backupCameraKey(rescueCamera);
  const [reviewOptics, setReviewOptics] = useState<OpticsCandidate[]>([]);
  const [independentOptics, setIndependentOptics] = useState(readStaticReviewOptics);
  const [opticalRimGuide, setOpticalRimGuide] = useState<OpticalRimGuide>();
  const [reviewedGroundBoard, setReviewedGroundBoard] = useState<ReviewedGroundBoard>();
  const [reviewedGroundAddress, setReviewedGroundAddress] = useState<GroundAddressInput>();
  const [reviewedGroundSole, setReviewedGroundSole] = useState<{ clubKey: string; input: GroundSoleInput }>();
  const [image, setImage] = useState<{ index: number; url: string } | null>(null);
  const [playRequested, setPlaying] = useState(false);
  const [liveShotsRunning, setLiveShotsRunning] = useState(false);
  const [previousReplayHidden, setPreviousReplayHidden] = useState(replayHidden);
  if (previousReplayHidden !== replayHidden) {
    setPreviousReplayHidden(replayHidden);
    if (replayHidden) setPlaying(false);
  }

  const [speed, setSpeed] = useState(1);
  const [pacing, setPacing] = useState<ReplayPacing>('recorded');
  const [zoom, setZoom] = useState(1);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [minimumArea, setMinimumArea] = useState(200);
  const [view, setView] = useState('raw');
  const [showImagePose, setShowImagePose] = useState(false);
  const [threshold, setThreshold] = useState(220);
  const [markerThreshold, setMarkerThreshold] = useState(100);
  const recordedSettings = recording?.automatic_shot?.detection_settings;
  const savedDetection = validLiveDetection(recordedSettings) ? recordedSettings : null;
  const [referenceFile, setReferenceFile] = useState<File | null>(null);
  const [analyzedReference, setAnalyzedReference] = useState<unknown>(null);
  const [useLiveClubCapture, setUseLiveClubCapture] = useState(false);
  const [replayCalibrationNotice, setReplayCalibrationNotice] = useState('');
  const [clubProfile, setClubProfile] = useState<ClubMarkerProfile | null>(null);
  const [metricProfile, setMetricProfile] = useState<MetricProfile | null>(null);
  const nativePartialRevision =
    recording?.automatic_shot?.replay_calibration_revision ?? recording?.automatic_shot?.calibration_id;
  const nativePartialIndex = savedDeparture(recording)?.[0];
  const nativePartialTarget = nativePartialIndex === undefined ? undefined : recording?.frames[nativePartialIndex];

  const [selectedLiveProfile, setSelectedLiveProfile] = useState<{
    club: ClubMarkerProfile | null;
    identity: MetricProfile | null;
  }>({ club: null, identity: null });
  const soleClubKey =
    clubProfile && metricProfile
      ? groundSoleClubBinding(metricProfile.playerId, metricProfile.clubId, clubProfile)
      : undefined;
  const [soleClubBag, setSoleClubBag] = useState(readClubBag);
  useEffect(() => observeClubBag(() => setSoleClubBag(readClubBag())), []);
  const savedSoleClub = soleClubBag.profiles.find(
    (item) => item.id === metricProfile?.clubId && item.playerId === metricProfile?.playerId
  );
  const boundStudioSole =
    studioSole &&
    savedSoleClub &&
    studioSole.clubKey === soleClubKey &&
    groundSoleClubBinding(savedSoleClub.playerId, savedSoleClub.id, savedSoleClub) === studioSole.clubKey &&
    currentScanCandidate(savedSoleClub, studioSole.result.mesh_sha256)?.reviewedInput ===
      JSON.stringify(studioSole.evidence.registration)
      ? studioSole
      : undefined;
  const boundGroundSole =
    boundStudioSole ?? (reviewedGroundSole?.clubKey === soleClubKey ? reviewedGroundSole?.input : undefined);
  const boundGroundClub =
    clubProfile?.live_metric_setup &&
    reviewedGroundBoard?.optics === clubProfile.calibration_json &&
    (!reviewedGroundAddress ||
      reviewedGroundAddress.measured_ball_radius_mm === clubProfile.live_metric_setup.ball_radius_mm)
      ? { ...clubProfile, live_metric_setup: clubProfile.live_metric_setup }
      : undefined;
  const [analyzedClub, setAnalyzedClub] = useState<ClubMarkerProfile | null>(null);
  const [markerCount, setMarkerCount] = useState(4);
  const [diagnostic, setDiagnostic] = useState<string | null>(null);
  const [last, setLast] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [autoAnalyze, setAutoAnalyze] = useState(false);
  const automatic = useRef({ autoAnalyze, threshold, minimumArea, markerCount, markerThreshold, clubProfile });
  useEffect(() => {
    automatic.current = { autoAnalyze, threshold, minimumArea, markerCount, markerThreshold, clubProfile };
  }, [autoAnalyze, threshold, minimumArea, markerCount, markerThreshold, clubProfile]);
  const active = ['countdown', 'recording', 'finalizing'].includes(status?.state ?? '');
  const id = recording?.id;
  const originalImport = recording?.import_provenance;
  const candidateDiagnostic =
    recording?.capture_purpose === 'automatic_candidate_diagnostic' ? recording.candidate_diagnostic : undefined;
  const replayOnly = Boolean(originalImport || candidateDiagnostic);
  const review = recording?.candidate_review;
  const savedBracket = savedDeparture(recording);
  const savedConfirmation = savedDepartureConfirmation(recording);
  const frame = recording?.frames[index];
  const nextFrame = recording?.frames[index + 1];
  const step = replayPlaybackStep(frame, nextFrame, pacing);
  const playing = playRequested && step.delayMs !== null;
  const persistedOptics = useMemo(() => savedOpticsCatalog(soleClubBag.profiles), [soleClubBag]);
  const reviewedOpticsChoices = useMemo(() => {
    // The explicitly archived standalone revision survives a later session fit;
    // neither candidate is automatically installed into live measurement.
    const options = new Map<string, OpticsCandidate>();
    for (const candidate of [...independentOptics, ...reviewOptics, ...persistedOptics]) {
      if (!options.has(candidate.candidate_sha256)) options.set(candidate.candidate_sha256, candidate);
    }
    return [...options.values()];
  }, [independentOptics, reviewOptics, persistedOptics]);
  const fittedOptics =
    lastOptics &&
    recording &&
    recording.id !== lastOptics.recording_id &&
    sameOpticsCamera(lastOptics, recording.identity?.opened, recording.mode)
      ? lastOptics
      : null;
  const matchingOptics =
    fittedOptics ??
    (recording ? chooseSavedOptics(persistedOptics, recording.identity?.opened, recording.mode, recording.id) : null);
  const savedOptics =
    recording && !replayOnly && metricProfile?.guest === false
      ? savedContactOptics(clubProfile?.calibration_json, recording)
      : null;
  const savedFaceGeometry =
    savedOptics && clubProfile?.live_metric_setup && metricProfile
      ? { setup: clubProfile.live_metric_setup, clubName: metricProfile.clubName }
      : undefined;
  const guidedOptics =
    savedOptics && metricProfile
      ? { ...savedOptics, source: 'Saved optics from ' + metricProfile.clubName }
      : matchingOptics
        ? {
            raw: JSON.stringify(matchingOptics),
            digest: matchingOptics.candidate_sha256,
            source: fittedOptics ? 'Optics fitted in this session' : 'Saved camera optics',
          }
        : null;
  const suggestedContactPairs = useMemo(
    () => (recording && analysis ? replayContactBrackets(recording, analysis) : []),
    [recording, analysis]
  );
  const addressProposal = useMemo(
    () => (recording ? opticalAddressProposal(recording, analysis, index) : undefined),
    [recording, analysis, index]
  );
  const observation = analysis?.frames[index];
  const profileReplayCount =
    analysis?.expected_markers === 5
      ? 5
      : analysis?.expected_markers === 4 &&
          !analysis.marker_tracking?.reference &&
          (analyzedClub?.reference_px.length === 4 ||
            analysis.real_shot_tracking?.shots.some((shot) => shot.local_clubhead?.angle_reference === 'club_profile'))
        ? 4
        : undefined;
  const profileReplayName = profileReplayCount === 5 ? 'five-dot' : 'four-dot';
  const profileObservation =
    profileReplayCount && view === 'tracking'
      ? replayProfileObservation(analysis?.real_shot_tracking, index, profileReplayCount)
      : null;
  const profileDots = profileObservation?.dots;
  const profileFromRecording = !!recording && !!recording.identity?.opened && !(useLiveClubCapture && liveCamera);
  const profileCamera =
    profileFromRecording && recording?.identity?.opened
      ? { identity: recording.identity.opened, mode: recording.mode }
      : liveCamera;
  const profileMode = profileCamera?.mode;
  const profileIdentity = profileCamera?.identity;
  const recoveredDraftOptics =
    backupOptics?.cameraKey === rescueCameraKey &&
    sameOpticsCamera(backupOptics.candidate, profileIdentity, profileMode)
      ? backupOptics.candidate
      : null;
  const currentProfileOptics =
    recoveredDraftOptics ??
    (lastOptics && sameOpticsCamera(lastOptics, profileIdentity, profileMode)
      ? lastOptics
      : chooseSavedOptics(persistedOptics, profileIdentity, profileMode));
  const profileOpticsJson = currentProfileOptics ? JSON.stringify(currentProfileOptics) : null;
  const profileGeometry =
    lastMarkerCandidate &&
    profileMode &&
    profileIdentity === lastMarkerCandidate.identity &&
    Object.keys(profileMode).length === Object.keys(lastMarkerCandidate.mode).length &&
    Object.entries(profileMode).every(([key, value]) => lastMarkerCandidate.mode[key] === value)
      ? lastMarkerCandidate.raw
      : null;
  const matchesLive = (profile: ClubMarkerProfile | null) =>
    !!(
      profile &&
      liveCamera?.identity === profile.camera_identity &&
      Object.keys(liveCamera.mode).length === Object.keys(profile.mode).length &&
      Object.entries(liveCamera.mode).every(([key, value]) => profile.mode[key] === value)
    );
  const chosenLive = desktop ? selectedLiveProfile.club : clubProfile;
  const liveClub = matchesLive(chosenLive) ? chosenLive : null;
  const liveIdentity = desktop ? selectedLiveProfile.identity : metricProfile;

  useEffect(() => {
    if (!expanded) return;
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
  }, [expanded]);

  useEffect(() => {
    if (!expanded || status?.state !== 'complete' || !status.id || autoOpened.current === status.id) return;
    const recordingId = status.id;
    const options = automatic.current;
    const version = ++openVersion.current;
    let cancelled = false;
    void (async () => {
      try {
        const value: Recording = await (await setupRequest('continuous-open', { id: recordingId })).json();
        if (cancelled || openVersion.current !== version) return;
        autoOpened.current = recordingId;
        setSelected(recordingId);
        setPlaying(false);
        setIndex(0);
        setImage(null);
        setLast(Math.max(0, value.frames.length - 1));
        setClubProfile(null);
        setMetricProfile(null);
        setRecording(value);
        setReplayCalibrationNotice('');
        setUseLiveClubCapture(false);
        setAnalysis(null);
        setRecordings((await (await setupRequest('continuous-list')).json()).recordings);
        if (
          options.autoAnalyze &&
          value.capture_purpose !== 'optics_checkerboard' &&
          !cancelled &&
          openVersion.current === version
        ) {
          const profile = options.clubProfile;
          const compatible =
            profile?.camera_identity === value.identity?.opened &&
            JSON.stringify(profile?.mode) === JSON.stringify(value.mode)
              ? profile
              : null;
          const response = await setupRequest('continuous-analyze', {
            id: recordingId,
            threshold: options.threshold,
            minimum_area: options.minimumArea,
            marker_count: options.markerCount,
            marker_threshold: options.markerThreshold,
            club_profile: compatible ?? undefined,
          });
          const nextAnalysis = await response.json();
          if (!cancelled && openVersion.current === version) {
            setAnalysis(nextAnalysis);
            setAnalyzedReference(null);
            setAnalyzedClub(compatible);
            setView('observations');
          }
        }
      } catch (failure) {
        if (!cancelled && openVersion.current === version)
          setError(failure instanceof Error ? failure.message : 'Recording could not be opened');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [expanded, status?.id, status?.state]);

  useEffect(() => {
    if (!recording || !expanded || replayHidden) return;
    const controller = new AbortController();
    let url: string | undefined;
    void setupRequest(
      'continuous-frame',
      {
        id: recording.id,
        index,
        view: ['enhanced', 'observations', 'tracking'].includes(view) ? 'raw' : view,
        threshold,
        marker_count: markerCount,
      },
      controller.signal
    )
      .then(async (response) => ({
        blob: await response.blob(),
        label: response.headers.get('X-OpenFlight-Replay-Diagnostic'),
      }))
      .then(({ blob, label }) => {
        if (!controller.signal.aborted) {
          url = URL.createObjectURL(blob);
          setImage({ index, url });
          setDiagnostic(label);
        }
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) {
          setPlaying(false);
          setError(failure.message);
        }
      });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [recording, index, expanded, replayHidden, view, threshold, markerCount]);

  useEffect(() => {
    if (replayHidden || !playing || !image || image.index !== index || step.delayMs === null) return;
    const timer = window.setTimeout(() => setIndex(index + 1), step.delayMs / speed);
    return () => window.clearTimeout(timer);
  }, [replayHidden, playing, image, index, step.delayMs, speed]);

  async function run(action: () => Promise<void>) {
    setError('');
    setBusy(true);
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Recording request failed');
    } finally {
      setBusy(false);
    }
  }

  async function recognizeLiveClub(
    profiles: ClubMarkerProfile[],
    signal: AbortSignal,
    liveMarkerThreshold = liveDetection?.marker_threshold ?? markerThreshold
  ) {
    const response = await setupRequest(
      'live-setup-reference',
      {
        marker_threshold: liveMarkerThreshold,
        profiles: profiles.map(({ reference_px }) => ({ reference_px })),
      },
      signal
    );
    return (await response.json()).recognition?.profile_index ?? null;
  }

  async function resolveLiveClub(armedMarkerThreshold?: number) {
    const snapshot = liveCandidates.current;
    if (!snapshot?.choices.length || snapshot.choices.length > 24) return null;
    const revision = liveSelectionRevision.current;
    let match = null;
    try {
      match = await recognizeLiveClub(
        snapshot.choices.map(({ club }) => club),
        AbortSignal.timeout(1000),
        armedMarkerThreshold
      );
    } catch {
      // The unprofiled automatic registration still works without a recognizable club.
    }
    const current = liveCandidates.current;
    if (
      revision !== liveSelectionRevision.current ||
      snapshot.cameraKey !== current?.cameraKey ||
      JSON.stringify(snapshot.choices) !== JSON.stringify(current?.choices)
    )
      throw new Error('The active player, camera or club selection changed. Try again.');
    if (!Number.isInteger(match) || !snapshot.choices[match]) return null;
    const selected = snapshot.choices[match];
    return {
      ...selected,
      adopt: () => {
        // A manual selection made while the server was queuing this club is
        // more recent. Keep it in the picker instead of replacing it.
        if (
          revision !== liveSelectionRevision.current ||
          snapshot.cameraKey !== liveCandidates.current?.cameraKey ||
          JSON.stringify(snapshot.choices) !== JSON.stringify(liveCandidates.current?.choices)
        )
          return;
        liveSelectionRevision.current += 1;
        setSelectedLiveProfile({ club: selected.club, identity: selected.profile });
      },
    };
  }

  async function openSavedRecording(recordingId: string): Promise<boolean> {
    const version = ++openVersion.current;
    const value: Recording = await (await setupRequest('continuous-open', { id: recordingId })).json();
    if (openVersion.current !== version) return false;
    setSelected(recordingId);
    setRecordings((entries) => [recordingId, ...entries.filter((entry) => entry !== recordingId)]);
    setPlaying(false);
    setIndex(savedDeparture(value)?.[0] ?? 0);
    setImage(null);
    setLast(Math.max(0, value.frames.length - 1));
    setClubProfile(null);
    setMetricProfile(null);
    setRecording(value);
    setReplayCalibrationNotice('');
    setUseLiveClubCapture(false);
    setAnalysis(null);
    const replay = value.automatic_shot;
    const revision = replay?.replay_calibration_revision ?? replay?.calibration_id;
    if (!value.import_provenance && replay?.club_id && revision) {
      const bag = readClubBag();
      const available = bag.profiles.filter((club) => club.id === replay.club_id);
      const profile = available.length === 1 ? available[0] : null;
      const player = bag.players.find((owner) => owner.id === profile?.playerId);
      if (!profile || !player || !profile.live_metric_setup) {
        setReplayCalibrationNotice('The original reviewed club calibration is not available. No substitute was used.');
      } else {
        try {
          const receipt = await (
            await setupRequest('continuous-replay-calibration', {
              id: recordingId,
              club_id: profile.id,
              club_profile: profile,
            })
          ).json();
          if (openVersion.current !== version) return false;
          if (receipt.revision !== revision || receipt.physically_validated !== false)
            throw new Error('Original calibration could not be verified.');
          setClubProfile(profile);
          setMarkerCount(profile.reference_px.length);
          setMetricProfile({
            playerId: player.id,
            playerName: player.name,
            clubId: profile.id,
            clubName: profile.club,
            guest: false,
          });
          setReplayCalibrationNotice(
            `Original saved calibration loaded for ${profile.club}. This does not validate physical accuracy.`
          );
        } catch {
          if (openVersion.current === version)
            setReplayCalibrationNotice(
              'The saved calibration no longer matches this recording. No substitute was used.'
            );
        }
      }
    }
    return true;
  }

  const openHistoryReplay = onOpenSavedReplay
    ? (recordingId: string) => {
        onOpenSavedReplay();
        void run(async () => {
          await openSavedRecording(recordingId);
        });
      }
    : undefined;

  async function download(first: number, end: number) {
    if (!id) throw new Error('Select a recording before downloading.');
    await downloadRecordingZip(id, { first, last: end });
  }

  async function exportCompactAnalysis(originalCenterFrame?: number) {
    if (!analysis || !id) throw new Error('Analyze the selected recording before exporting.');
    const response = await setupRequest('continuous-analyze', {
      id,
      threshold: analysis.threshold,
      minimum_area: analysis.minimum_area,
      marker_count: analysis.expected_markers,
      marker_threshold: analysis.marker_tracking.threshold,
      marker_reference: analyzedReference,
      club_profile: analyzedClub ?? undefined,
      report_zip: true,
      original_center_frame: originalCenterFrame,
    });
    if (!response.headers.get('Content-Type')?.toLowerCase().startsWith('application/zip')) {
      throw new Error('The local analysis export did not return a ZIP.');
    }
    const url = URL.createObjectURL(await response.blob());
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download =
      originalCenterFrame === undefined
        ? `face-impact-${id}-analysis.zip`
        : `face-impact-${id}-analysis-originals-${originalCenterFrame}.zip`;
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <details
      className="impact-controls"
      open={desktop ? true : undefined}
      onToggle={desktop ? undefined : (event) => setExpanded(event.currentTarget.open)}
    >
      <summary hidden={desktop}>Continuous Recording and Frame Replay</summary>
      <FaceImpactDesktopArea page={page} area="live">
        {expanded && (
          <FaceImpactAutomaticShots
            threshold={liveDetection?.threshold ?? threshold}
            minimumArea={liveDetection?.minimum_area ?? minimumArea}
            markerThreshold={liveDetection?.marker_threshold ?? markerThreshold}
            club={liveClub}
            profile={desktop || liveClub ? liveIdentity : null}
            manualActive={active}
            visible={!desktop || page === 'live'}
            captureWindow={captureWindow}
            retentionLimit={retentionLimit}
            diagnosticLimit={diagnosticLimit}
            onChangeDiagnosticLimit={onChangeDiagnosticLimit}
            onDiagnosticStarted={onDiagnosticStarted}
            onRetentionStarted={onRetentionStarted}
            onChangeRetention={onChangeRetention}
            onOpenRecordings={onOpenSavedReplay}
            onOpenHistory={onOpenHistory}
            onOpenReplay={openHistoryReplay}
            onOpenSetup={onOpenSetup}
            onInputDiagnostics={onInputDiagnostics}
            desktop={desktop}
            artworkSide={artworkSide}
            onQuickClubTarget={setQuickClubTarget}
            onQuickPlayerTarget={setQuickPlayerTarget}
            resolveLiveClub={desktop && liveCamera ? resolveLiveClub : undefined}
            onRunningChange={setLiveShotsRunning}
          />
        )}
      </FaceImpactDesktopArea>
      <p hidden={replayHidden}>
        Record uses the running ELP camera. Export writes one ZIP with the frames and shot-metadata.json (mode,
        requested FPS, exposure, gain and host timestamps). Host time is not sensor exposure time, and the file is not a
        face-impact measurement.
      </p>
      <label hidden={replayHidden}>
        <input type="checkbox" checked={autoAnalyze} onChange={(event) => setAutoAnalyze(event.target.checked)} />
        Automatically analyze completed recordings for ball departure
      </label>
      <div className="impact-controls__fields" hidden={replayHidden}>
        <button
          disabled={busy || active}
          onClick={() =>
            void run(async () => {
              setSeconds(5);
              setCountdown(3);
              setStatus(await (await setupRequest('continuous-start', { seconds: 5, countdown: 3 })).json());
            })
          }
        >
          Record shot
        </button>
        <button
          disabled={busy || !recording?.frames.length}
          onClick={() => void run(() => download(0, recording ? recording.frames.length - 1 : 0))}
        >
          Export shot ZIP
        </button>
      </div>
      {desktop && (
        <section hidden={replayHidden} className="impact-controls" aria-label="Import original frames">
          <label>
            Original OpenFlight recording ZIP
            <input
              type="file"
              accept=".zip,application/zip"
              disabled={busy || active || liveShotsRunning}
              onChange={(event) => {
                setOriginalUpload(event.target.files?.[0] ?? null);
                setImportNotice('');
              }}
            />
          </label>
          <button
            type="button"
            disabled={busy || active || liveShotsRunning || !originalUpload}
            onClick={() =>
              void run(async () => {
                if (!originalUpload) return;
                setImportNotice('Checking original frame hashes and saving an independent Replay copy…');
                try {
                  const imported = await uploadOriginalRecording(originalUpload);
                  await openSavedRecording(imported.recording_id);
                  setImportNotice(`${imported.frames} original frames verified and opened for Replay.`);
                } catch (failure) {
                  setImportNotice('');
                  throw failure;
                }
              })
            }
          >
            Import original recording ZIP
          </button>
          <p>Imports NV12, YUY2 or grayscale for local Replay. The ZIP and existing recordings stay unchanged.</p>
          {importNotice && <p role="status">{importNotice}</p>}
        </section>
      )}
      <div className="impact-controls__fields" hidden={replayHidden}>
        <label>
          Duration (seconds)
          <input
            type="number"
            min="1"
            max="15"
            list="recording-durations"
            value={seconds}
            onChange={(event) => setSeconds(Number(event.target.value))}
          />
          <datalist id="recording-durations">
            {[1, 3, 5, 10, 15].map((value) => (
              <option key={value} value={value} />
            ))}
          </datalist>
        </label>
        <label>
          Countdown
          <select value={countdown} onChange={(event) => setCountdown(Number(event.target.value))}>
            {[0, 3, 5, 10].map((value) => (
              <option key={value} value={value}>
                {value} s
              </option>
            ))}
          </select>
        </label>
        <button
          disabled={busy || active}
          onClick={() =>
            void run(async () => {
              setStatus(await (await setupRequest('continuous-start', { seconds, countdown })).json());
            })
          }
        >
          Start Recording
        </button>
        <button
          disabled={busy || !active}
          onClick={() =>
            void run(async () => {
              setStatus((await (await setupRequest('continuous-stop')).json()).recording);
            })
          }
        >
          Stop Recording
        </button>
      </div>
      {status && (
        <p role="status" hidden={replayHidden}>
          {status.state === 'recording' ? 'REC' : status.state} · {status.elapsed_seconds.toFixed(1)} s
          {status.state === 'countdown' && ` · starts in ${Math.ceil(status.countdown_remaining)} s`}
          {' · '}
          {status.received} received / {status.written} written · queue {status.queue_depth}/{status.queue_capacity}
          {' · '}
          {status.rejected} rejected · {status.unwritten ?? 'unknown'} unwritten
          {' · '}
          {status.observed_fps?.toFixed(1) ?? 'unknown'} observed FPS
          {' · '}
          {Math.round(status.estimated_bytes / 1e6)} MB estimated
          {' · '}
          {Math.round(status.free_bytes_at_start / 1e6)} MB free at start
          {status.error && ` · ${status.error}`}
        </p>
      )}
      <div className="impact-controls__fields" hidden={replayHidden}>
        <button
          disabled={busy}
          onClick={() =>
            void run(async () => {
              setRecordings((await (await setupRequest('continuous-list')).json()).recordings);
            })
          }
        >
          Refresh recordings
        </button>
        <label>
          Saved recording
          <select value={selected} onChange={(event) => setSelected(event.target.value)}>
            <option value="">Select recording</option>
            {recordings.map((value) => (
              <option key={value}>{value}</option>
            ))}
          </select>
        </label>
        <button
          disabled={busy || !selected}
          onClick={() =>
            void run(async () => {
              await openSavedRecording(selected);
            })
          }
        >
          Open recording
        </button>
      </div>
      {replayCalibrationNotice && (
        <p hidden={replayHidden} role="status" aria-label="Original Replay calibration">
          {replayCalibrationNotice}
        </p>
      )}
      {!desktop && !profileCamera && <OfflineRealShotProfileBackup disabled={busy || active} />}
      {page === 'clubs' && recording?.identity?.opened && liveCamera && (
        <div className="impact-controls__fields">
          <button
            type="button"
            disabled={busy || active}
            onClick={() => setUseLiveClubCapture((usingLive) => !usingLive)}
          >
            {profileFromRecording ? 'Set up club using live camera' : 'Set up club using saved recording'}
          </button>
          <p>Club setup source: {profileFromRecording ? 'Saved recording' : 'Live camera'}.</p>
        </div>
      )}
      {(desktop || profileCamera) && (
        <RealShotClubProfiles
          quickClubTarget={quickClubTarget}
          quickPlayerTarget={quickPlayerTarget}
          quickClubCamera={liveCamera}
          quickClubId={liveIdentity?.clubId}
          onQuickClubCandidates={(snapshot) => {
            liveCandidates.current = snapshot;
          }}
          onQuickClubChange={(club, identity) => {
            liveSelectionRevision.current += 1;
            setSelectedLiveProfile({ club, identity });
          }}
          onQuickClubRecognize={liveCamera && !liveShotsRunning ? recognizeLiveClub : undefined}
          liveMarkerThreshold={
            !profileFromRecording && liveCamera ? (liveDetection?.marker_threshold ?? markerThreshold) : undefined
          }
          sessionMarkerGeometry={profileGeometry}
          sessionOpticsJson={profileOpticsJson}
          key={
            'club-profile-' +
            (profileFromRecording ? recording?.id : null) +
            `-${profileCamera?.identity ?? 'offline'}-${JSON.stringify(profileCamera?.mode)}`
          }
          page={page}
          cameraIdentity={profileCamera?.identity}
          mode={profileCamera?.mode}
          onOpenCalibration={onOpenSetup ? () => onOpenSetup('calibration') : undefined}
          livePreviewPaused={liveShotsRunning}
          disabled={busy || active}
          onDetectReference={
            profileCamera
              ? async () => {
                  setPlaying(false);
                  const response = await setupRequest(
                    profileFromRecording ? 'continuous-setup-reference' : 'live-setup-reference',
                    {
                      id: recording?.id,
                      index,
                      marker_threshold: profileFromRecording
                        ? markerThreshold
                        : (liveDetection?.marker_threshold ?? markerThreshold),
                    }
                  );
                  return (await response.json()).reference_px;
                }
              : undefined
          }
          onRecognizeProfile={
            profileCamera
              ? async (profiles) => {
                  setPlaying(false);
                  const response = await setupRequest(
                    profileFromRecording ? 'continuous-setup-reference' : 'live-setup-reference',
                    {
                      id: recording?.id,
                      index,
                      marker_threshold: profileFromRecording
                        ? markerThreshold
                        : (liveDetection?.marker_threshold ?? markerThreshold),
                      profiles: profiles.map(({ reference_px }) => ({ reference_px })),
                    }
                  );
                  return (await response.json()).recognition?.profile_index ?? null;
                }
              : undefined
          }
          onChange={(profile, identity) => {
            const editingLive = page === 'clubs' && !profileFromRecording && !!liveCamera;
            const canUseForReplay =
              !editingLive ||
              !recording ||
              (profile &&
                profile.camera_identity === recording.identity?.opened &&
                Object.keys(profile.mode).length === Object.keys(recording.mode).length &&
                Object.entries(profile.mode).every(([key, value]) => recording.mode[key] === value));
            if (canUseForReplay) {
              if (recording && (profile?.reference_px.length === 4 || profile?.reference_px.length === 5))
                setMarkerCount(profile.reference_px.length);
              setClubProfile(profile);
              setMetricProfile(identity);
            }
            if (desktop && (matchesLive(profile) || (!profile && (!recording || editingLive)))) {
              liveSelectionRevision.current += 1;
              setSelectedLiveProfile({ club: profile, identity });
            }
          }}
        />
      )}
      <FaceImpactDesktopArea page={page} area="calibration">
        {page === 'calibration' &&
          typeof window !== 'undefined' &&
          window.openFlightDesktop?.preferredCameraStartup &&
          onOpenSetup && (
            <CalibrationBackupPreview
              key={rescueCameraKey}
              camera={rescueCamera}
              disabled={busy || active || liveShotsRunning}
              onClear={() => setBackupOptics(null)}
              onUse={(candidate) => {
                if (!rescueCameraKey || !sameOpticsCamera(candidate, rescueCamera?.identity, rescueCamera?.mode))
                  return;
                setBackupOptics({ candidate, cameraKey: rescueCameraKey });
                setUseLiveClubCapture(true);
                onOpenSetup('clubs');
              }}
            />
          )}
        {desktop && (
          <section aria-label="Capture checkerboard views" className="impact-controls">
            <h2>Capture checkerboard views</h2>
            <p>
              Keep the camera and focus fixed in your training mode. After a three-second countdown, move a measured
              checkerboard through different positions, distances and tilts for twelve seconds. Hold the board still
              briefly at each position. The clip saves up to six original views per second, not a complete shot.
            </p>
            <button
              type="button"
              disabled={busy || active || liveShotsRunning || !liveCamera}
              onClick={() =>
                void run(async () => {
                  const response = await setupRequest('continuous-start', {
                    purpose: 'optics_checkerboard',
                    seconds: 12,
                    countdown: 3,
                  });
                  setStatus(await response.json());
                })
              }
            >
              Capture and keep checkerboard views
            </button>
            {liveShotsRunning && <p>Stop automatic shots before capturing a calibration board.</p>}
            {!liveCamera && <p>Connect a camera and wait for an original preview before capturing views.</p>}
            {status?.capture_purpose === 'optics_checkerboard' && (
              <>
                <p role="status">
                  {status.state === 'countdown'
                    ? `Start in ${Math.ceil(status.countdown_remaining)} s`
                    : `${status.written} original checkerboard sample frames · ${status.state}`}
                  {status.error ? ` · ${status.error}` : ''}
                </p>
                {active && (
                  <button
                    type="button"
                    onClick={() =>
                      void run(async () => {
                        setStatus((await (await setupRequest('continuous-stop')).json()).recording);
                      })
                    }
                  >
                    Stop checkerboard capture
                  </button>
                )}
              </>
            )}
            {recording?.capture_purpose === 'optics_checkerboard' && (
              <p>Checkerboard clip open. Enter measured dimensions below and let OpenFlight find suitable views.</p>
            )}
            {error && <p role="alert">{error}</p>}
          </section>
        )}
        {desktop && !recording && (
          <p>Capture a checkerboard here or open an existing clip in Replay &amp; Recordings.</p>
        )}
        {originalImport && <p>Imported originals are available in Replay, not as live calibration evidence.</p>}
        {recording && !replayOnly && (
          <RealShotOpticalRimReview key={'rim-' + recording.id} recording={recording} onGuide={setOpticalRimGuide} />
        )}

        {recording && !replayOnly && (
          <RealShotOpticalEdgeSupportReview
            key={'optical-edges-' + recording.id}
            recording={recording}
            proposal={addressProposal}
          />
        )}
        {recording && !replayOnly && (
          <RealShotGroundBoardReview
            key={JSON.stringify([recording.id, index, guidedOptics?.digest])}
            recordingId={recording.id}
            frameIndex={index}
            frameSha={recording.frames[index]?.sha256}
            optics={guidedOptics}
            onUse={(value) => {
              setReviewedGroundBoard(value);
              setReviewedGroundAddress(undefined);
            }}
          />
        )}
        {soleClubKey && (
          <RealShotGroundSoleReview
            key={soleClubKey}
            onUse={(input) => setReviewedGroundSole({ clubKey: soleClubKey, input })}
          />
        )}
        {recording && !replayOnly && reviewedGroundBoard && (
          <RealShotGroundAddressReview
            key={JSON.stringify([recording.id, index, reviewedGroundBoard.source, reviewedGroundBoard.optics])}
            board={reviewedGroundBoard}
            recording={recording}
            frameIndex={index}
            onClearBoard={() => {
              setReviewedGroundBoard(undefined);
              setReviewedGroundAddress(undefined);
            }}
            onUse={setReviewedGroundAddress}
          />
        )}
        {recording && !replayOnly && (
          <RealShotContactEvidenceDraft
            key={JSON.stringify([
              recording.id,
              metricProfile?.playerId,
              metricProfile?.clubId,
              guidedOptics?.raw,
              savedFaceGeometry,
            ])}
            recording={recording}
            optics={guidedOptics}
            savedGeometry={savedFaceGeometry}
            rimGuide={opticalRimGuide}
            suggestedPairs={suggestedContactPairs}
          />
        )}
        {recording && !replayOnly && (
          <RealShotCalibration
            key={`optics-${recording.id}`}
            recordingId={recording.id}
            disabled={busy || active}
            frameIndex={index}
            markerThreshold={markerThreshold}
            onCandidate={(candidate) => {
              setLastOptics(candidate);
              setReviewOptics((entries) =>
                [candidate, ...entries.filter((row) => row.candidate_sha256 !== candidate.candidate_sha256)].slice(
                  0,
                  16
                )
              );
            }}
            onSaveStaticOptics={
              desktop ? (candidate) => setIndependentOptics(saveStaticReviewOptics(candidate)) : undefined
            }
            sessionOptics={matchingOptics}
            onOpenClubLibrary={desktop && onOpenSetup ? () => onOpenSetup('clubs') : undefined}
          />
        )}
        {recording && !replayOnly && (
          <RealShotMultiviewCalibration
            key={`multiview-${recording.id}`}
            guidedNavigation={desktop}
            guidedStartOptics={desktop && page === 'calibration' ? matchingOptics : null}
            standaloneGuideOptics={
              desktop && page === 'calibration' ? staticOpticsForRecording(independentOptics, recording) : undefined
            }

            recordingId={recording.id}
            sessionOptics={matchingOptics}
            onMarkerCandidate={(raw) => {
              const identity = recording.identity?.opened;
              if (identity) setLastMarkerCandidate({ raw, identity, mode: recording.mode });
            }}
            frameIndex={index}
            disabled={busy || active}
          />
        )}
        {desktop && (
          <>
            <StaticCameraPairReview
              optics={reviewedOpticsChoices}
              recordings={recordings}
              disabled={busy || active || liveShotsRunning}
            />
            <StaticReviewOpticsBackup
              count={independentOptics.length}
              disabled={busy || active || liveShotsRunning}
              onRestore={setIndependentOptics}
            />
          </>
        )}
      </FaceImpactDesktopArea>
      {desktop && (
        <FaceImpactDesktopArea page={page} area="history">
          <RealShotOutcomeHistory desktop visible={page === 'history'} onOpenReplay={openHistoryReplay} />
        </FaceImpactDesktopArea>
      )}
      <RealShotMetricReview
        page={page}
        key={recording ? `metric-${recording.id}` : 'history'}
        recordingId={replayOnly ? undefined : recording?.id}
        profile={metricProfile}
      />
      {recording && (
        <FaceImpactDesktopArea page={page} area="replay">
          <>
            {desktop &&
              recording?.source === 'native_camera_diagnostic' &&
              recording.identity?.backend === 'media_foundation' &&
              recording.capture_purpose === 'automatic_shot_window' &&
              recording.state === 'complete' &&
              recording.mode.pixel_format === 'NV12' &&
              nativePartialRevision &&
              nativePartialTarget?.sha256 &&
              clubProfile?.live_metric_setup &&
              metricProfile?.clubId &&
              metricProfile.clubId === recording.automatic_shot?.club_id && (
                <NativeReplayPartialRim
                  key={JSON.stringify([recording.id, nativePartialRevision, clubProfile])}
                  recordingId={recording.id}
                  mode={recording.mode}
                  original={{ index: nativePartialTarget.index, sha256: nativePartialTarget.sha256 }}
                  clubId={metricProfile.clubId}
                  clubProfile={clubProfile}
                  revision={nativePartialRevision}
                />
              )}

            <RecordedLumaWindowReview
              key={'luma-' + recording.id}
              recordingId={recording.id}
              frameIndex={index}
              frameCount={recording.frames.length}
            />
            {!replayOnly && (
              <RealShotGroundReplayReview
                key={JSON.stringify([
                  recording.id,
                  soleClubKey,
                  reviewedGroundBoard,
                  reviewedGroundAddress,
                  boundGroundSole,
                ])}
                recordingId={recording.id}
                onRemoveStudioSole={boundStudioSole ? onRemoveStudioSole : undefined}
                readiness={[!!reviewedGroundBoard, !!reviewedGroundAddress, !!boundGroundSole, !!boundGroundClub]}
                guided={
                  reviewedGroundBoard && reviewedGroundAddress && boundGroundSole && boundGroundClub
                    ? {
                        recording,
                        currentIndex: index,
                        club: boundGroundClub,
                        inputs: { board: reviewedGroundBoard, address: reviewedGroundAddress, sole: boundGroundSole },
                      }
                    : undefined
                }
              />
            )}
          </>
        </FaceImpactDesktopArea>
      )}
      {recording && (
        <p hidden={replayHidden}>
          {recording.state} · {recording.frames.length} indexed frames
          {recording.capture_purpose === 'optics_checkerboard' && ' · Sampled checkerboard views, not a shot recording'}
        </p>
      )}
      {originalImport && (
        <p hidden={replayHidden} aria-label="Imported recording provenance">
          Replay copy of original frames {originalImport.original_first_index}–{originalImport.original_last_index}.
          Saved frame hashes were checked on import. Producer metadata and camera timing are not physically verified.
        </p>
      )}
      {recording && candidateDiagnostic && (
        <section className="impact-controls" hidden={replayHidden} aria-label="Candidate diagnostic review">
          <h2>Candidate diagnostic review</h2>
          <p>
            Detector: {candidateDecisions[candidateDiagnostic.decision]}
            {' · '}
            {candidateDiagnostic.reason.replaceAll('_', ' ')}
          </p>
          <p>Operator: {review ? candidateReviewLabels[review.classification] : 'Not reviewed'}</p>
          <p>This annotation is exported with the clip. Use Shot history to exclude a saved false shot.</p>
          <div className="impact-controls__fields">
            {(Object.keys(candidateReviewLabels) as CandidateClassification[]).map((classification) => (
              <button
                key={classification}
                type="button"
                disabled={busy}
                aria-pressed={review?.classification === classification}
                onClick={() =>
                  void run(async () => {
                    const receipt = await (
                      await setupRequest('continuous-candidate-review', {
                        id: recording.id,
                        classification,
                      })
                    ).json();
                    setRecording((open) =>
                      open?.id === recording.id ? { ...open, candidate_review: receipt.candidate_review } : open
                    );
                  })
                }
              >
                {candidateReviewLabels[classification]}
              </button>
            ))}
            <button
              type="button"
              disabled={busy || !recording.frames.length}
              onClick={() => void run(() => download(0, recording.frames.length - 1))}
            >
              Export candidate ZIP
            </button>
          </div>
        </section>
      )}
      {recording && recording.capture_purpose !== 'optics_checkerboard' && (
        <div className="impact-controls__fields" hidden={replayHidden}>
          {savedDetection && (
            <section aria-label="Original live detection settings">
              <p>
                Recorded live settings: Ball luminance {savedDetection.threshold} · minimum ball area{' '}
                {savedDetection.minimum_area} px² · marker luminance {savedDetection.marker_threshold}.
              </p>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setThreshold(savedDetection.threshold);
                  setMinimumArea(savedDetection.minimum_area);
                  setMarkerThreshold(savedDetection.marker_threshold);
                  setAnalysis(null);
                  if (view === 'observations') setView('raw');
                }}
              >
                Copy recorded settings to Replay
              </button>
              <p>Changes Replay only. Offline analysis is not the original live analysis.</p>
            </section>
          )}
          <label>
            Expected markers
            <select value={markerCount} onChange={(event) => setMarkerCount(Number(event.target.value))}>
              <option value="3">3</option>
              <option value="4">4</option>
              <option value="5">5</option>
            </select>
          </label>
          <label>
            Analysis threshold
            <input
              type="number"
              min="0"
              max="254"
              value={threshold}
              onChange={(event) => setThreshold(Number(event.target.value))}
            />
          </label>
          <label>
            Minimum ball area (px²)
            <input
              type="number"
              min="25"
              max="100000"
              value={minimumArea}
              onChange={(event) => setMinimumArea(Number(event.target.value))}
            />
          </label>
          <label>
            Marker luminance threshold
            <input
              type="number"
              min="0"
              max="254"
              value={markerThreshold}
              onChange={(event) => setMarkerThreshold(Number(event.target.value))}
            />
          </label>
          <label>
            Labelled marker reference (optional JSON bundle)
            <input
              type="file"
              accept=".json,application/json"
              onChange={(event) => setReferenceFile(event.target.files?.[0] ?? null)}
            />
          </label>
          <button
            disabled={busy || !recording.frames.length}
            onClick={() =>
              void run(async () => {
                setPlaying(false);
                if (referenceFile && referenceFile.size > 1_500_000)
                  throw new Error('Marker reference bundle is too large');
                const markerReference: unknown = referenceFile ? JSON.parse(await referenceFile.text()) : null;
                setAnalysis(
                  await (
                    await setupRequest('continuous-analyze', {
                      id,
                      threshold,
                      minimum_area: minimumArea,
                      marker_count: markerCount,
                      marker_threshold: markerThreshold,
                      marker_reference: markerReference,
                      club_profile: clubProfile ?? undefined,
                    })
                  ).json()
                );
                setAnalyzedReference(markerReference);
                setAnalyzedClub(clubProfile);
                setView('observations');
              })
            }
          >
            Analyze Recording
          </button>
          {analysis && (
            <>
              <span>
                {analysis.indexed} indexed · {analysis.unique_payloads} unique · {analysis.repeated_payloads} repeated
                payloads
              </span>
              <button
                onClick={() => {
                  const url = URL.createObjectURL(
                    new Blob([JSON.stringify(analysis, null, 2)], { type: 'application/json' })
                  );
                  const anchor = document.createElement('a');
                  anchor.href = url;
                  anchor.download = `face-impact-${id}-observations.json`;
                  anchor.click();
                  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
                }}
              >
                Export analysis JSON
              </button>
              <button disabled={busy} onClick={() => void run(() => exportCompactAnalysis())}>
                Export compact analysis ZIP
              </button>
              <button disabled={busy || !frame} onClick={() => void run(() => exportCompactAnalysis(index))}>
                Export analysis with originals around frame {index}
              </button>
              <small>Includes up to nine byte-identical frames. It is not the complete original recording.</small>
              {analysis.departure_candidate_index !== null && (
                <button
                  onClick={() => {
                    setPlaying(false);
                    setIndex(analysis.departure_candidate_index ?? 0);
                  }}
                >
                  Go to departure candidate
                </button>
              )}
            </>
          )}
        </div>
      )}
      {recording && frame && (
        <FaceImpactDesktopArea page={page} area="replay">
          {savedBracket && (
            <p aria-label="Saved departure bracket">
              Saved ball departure: clip frames {savedBracket[0]} → {savedBracket[1]}. This is not a measured contact
              time.
            </p>
          )}
          {savedBracket && (
            <section aria-label="Saved departure confirmation">
              {savedConfirmation ? (
                <>
                  <p>
                    Saved confirmation: clip frame {savedConfirmation.index}
                    {savedConfirmation.original_export_frame_index !== undefined &&
                      ` · original frame ${savedConfirmation.original_export_frame_index}`}
                    . This is a recording receipt, not a measurement of contact time.
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      setPlaying(false);
                      setIndex(savedConfirmation.index);
                    }}
                  >
                    Go to saved confirmation
                  </button>
                </>
              ) : (
                <p>No original confirmation is available in this clip. Check whether the export includes it.</p>
              )}
            </section>
          )}
          <div className="impact-controls__fields">
            <button
              disabled={index === 0}
              onClick={() => {
                setPlaying(false);
                setIndex(index - 1);
              }}
            >
              Previous frame
            </button>
            <button
              disabled={index + 1 >= recording.frames.length}
              onClick={() => {
                setPlaying(false);
                setIndex(index + 1);
              }}
            >
              Next frame
            </button>
            <button
              disabled={recording.frames.length < 2 || (!!nextFrame && step.delayMs === null)}
              onClick={() => {
                if (!nextFrame) setIndex(0);
                setPlaying(!playing);
              }}
            >
              {playing ? 'Pause replay' : nextFrame ? 'Play replay' : 'Replay from start'}
            </button>
            <label>
              Playback timing
              <select
                value={pacing}
                onChange={(event) => {
                  setPlaying(false);
                  setPacing(event.target.value === 'fixed' ? 'fixed' : 'recorded');
                }}
              >
                <option value="recorded">Recorded delivery intervals</option>
                <option value="fixed">Fixed frame pace</option>
              </select>
            </label>
            <label>
              Replay speed
              <select value={speed} onChange={(event) => setSpeed(Number(event.target.value))}>
                {[0.1, 0.25, 0.5, 1].map((value) => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </label>
            <label>
              Timeline
              <input
                type="range"
                min="0"
                max={recording.frames.length - 1}
                value={index}
                onChange={(event) => {
                  setPlaying(false);
                  setIndex(Number(event.target.value));
                }}
              />
            </label>
            <label>
              Replay zoom
              <input
                type="range"
                min="1"
                max="4"
                step="0.25"
                value={zoom}
                onChange={(event) => setZoom(Number(event.target.value))}
              />
            </label>
            <label>
              Replay visualization
              <select value={view} onChange={(event) => setView(event.target.value)}>
                <option value="raw">Raw replay</option>
                <option value="enhanced">Enhanced replay</option>
                <option value="mask">Tracking mask (diagnostic)</option>
                <option value="markers">Unlabelled marker candidates</option>
                <option value="tracking" disabled={!analysis}>
                  Marker Tracking
                </option>
                <option value="observations" disabled={!analysis}>
                  Combined offline observations
                </option>
              </select>
            </label>
            {(view === 'mask' || view === 'markers') && (
              <label>
                Replay luminance threshold
                <input
                  type="number"
                  min="0"
                  max="254"
                  value={threshold}
                  onChange={(event) => setThreshold(Number(event.target.value))}
                />
              </label>
            )}
            {view === 'tracking' && profileReplayCount && (
              <label>
                <input
                  type="checkbox"
                  checked={showImagePose}
                  onChange={(event) => setShowImagePose(event.target.checked)}
                />
                Show image-plane club pose
              </label>
            )}
          </div>
          <p aria-label="Replay timing status">
            {step.source === 'end'
              ? 'End of recording.'
              : step.source === 'gap'
                ? 'A delivery gap is marked here. Step manually or choose Fixed frame pace to continue.'
                : step.source === 'unavailable'
                  ? 'No positive delivery interval is recorded here. Step manually or choose Fixed frame pace.'
                  : step.source === 'fixed'
                    ? 'Fixed display pace (8 frames per second at 1×), not recorded timing.'
                    : `Display paced by ${step.source === 'callback' ? 'driver callback' : 'host arrival'} intervals, not sensor exposure times.`}
          </p>
          <div style={{ overflow: 'auto', maxHeight: '50vh' }}>
            {image?.index === index && (
              <div style={{ position: 'relative', width: `${zoom * 100}%` }}>
                <img
                  alt="Recording replay"
                  src={image.url}
                  style={{
                    display: 'block',
                    width: '100%',
                    filter: view === 'enhanced' ? 'brightness(1.6) contrast(1.1)' : undefined,
                  }}
                />
                {(view === 'observations' || view === 'tracking') && observation && (
                  <svg
                    aria-hidden="true"
                    viewBox={`0 0 ${recording.mode.width} ${recording.mode.height}`}
                    style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}
                  >
                    {observation.ball && (
                      <circle
                        cx={observation.ball.x}
                        cy={observation.ball.y}
                        r={observation.ball.radius}
                        fill="none"
                        stroke="#55ffad"
                        strokeWidth="2"
                      />
                    )}
                    {view === 'observations' &&
                      observation.marker_candidates?.map(([x, y]) => (
                        <circle key={`${x}:${y}`} cx={x} cy={y} r={5} fill="none" stroke="#ffdc55" strokeWidth="2" />
                      ))}
                    {view === 'tracking' &&
                      !profileReplayCount &&
                      observation.marker_tracking?.tracks.map((track) => {
                        if (!track.position_px) return null;
                        const [x, y] = track.position_px;
                        const color = track.observed ? '#ffdc55' : '#72cafa';
                        return (
                          <g key={track.id}>
                            <circle
                              cx={x}
                              cy={y}
                              r={5}
                              fill="none"
                              stroke={color}
                              strokeWidth={2}
                              strokeDasharray={track.observed ? undefined : '3 2'}
                            />
                            <text x={x + 7} y={y} fill={color}>
                              {track.id}
                            </text>
                          </g>
                        );
                      })}
                    {profileDots?.map(({ x, y, state, slot }) => {
                      const color =
                        state === 'observed' ? '#ffdc55' : state === 'weak_observed' ? '#ff9b67' : '#72cafa';
                      return (
                        <g key={slot} data-profile-slot={slot} data-evidence={state}>
                          <circle
                            cx={x}
                            cy={y}
                            r={5}
                            fill="none"
                            stroke={color}
                            strokeWidth="2"
                            strokeDasharray={state === 'estimated' ? '3 2' : undefined}
                          />
                          <text x={x + 7} y={y} fill={color}>
                            M{slot}
                          </text>
                        </g>
                      );
                    })}
                    {showImagePose && profileObservation?.imagePose && (
                      <ReplayImagePoseOverlay
                        {...profileObservation.imagePose}
                        width={recording.mode.width}
                        height={recording.mode.height}
                      />
                    )}
                  </svg>
                )}
              </div>
            )}
          </div>
          {(view === 'observations' || view === 'tracking') && observation && (
            <p>
              {observation.state.replaceAll('_', ' ')} · {observation.marker_candidates?.length ?? 'ambiguous'}{' '}
              unlabelled markers
              {observation.duplicate_of_index != null && ` · duplicate of frame ${observation.duplicate_of_index}`}
              {observation.delivery_sequence_delta != null &&
                observation.delivery_sequence_delta !== 1 &&
                ' · discontinuous delivery sequence'}{' '}
              · uncalibrated diagnostic
            </p>
          )}
          {analysis?.real_shot_tracking && (
            <div aria-live="polite">
              <RealShotTrackingSummary report={analysis.real_shot_tracking} />
            </div>
          )}
          {view === 'tracking' && profileReplayCount && (
            <p role="status">
              {profileDots
                ? `${profileReplayName[0].toUpperCase()}${profileReplayName.slice(1)} profile · ${profileDots.filter((dot) => dot.state === 'observed').length} observed · ${profileDots.filter((dot) => dot.state === 'weak_observed').length} weak · ${profileDots.filter((dot) => dot.state === 'estimated').length} estimated. Colours: yellow observed, orange weak, dashed blue estimated. M1–M${profileReplayCount} are local profile slots, not verified physical identities.`
                : `No unambiguous ${profileReplayName} profile match for this frame. Switch to Observations to see unlabelled candidates.`}
              {profileObservation?.reacquiredObservedCount != null &&
                ` Pattern re-identified from ${profileObservation.reacquiredObservedCount === profileReplayCount ? 'all ' : ''}${profileObservation.reacquiredObservedCount} observed dots. It does not establish a continuous contact pose.`}
              {showImagePose &&
                (profileObservation?.imagePose
                  ? ' Dashes show a fitted centre and orientation in the image plane, not a 3D or contact measurement.'
                  : ' Fitted image-plane pose is unavailable for this frame.')}
            </p>
          )}
          {view === 'tracking' && !profileReplayCount && observation?.marker_tracking && (
            <p role="status">
              Marker tracking {observation.marker_tracking.status}
              {analysis?.marker_tracking.reference
                ? ` · reference ${analysis.marker_tracking.reference.revision} (${analysis.marker_tracking.reference.evidence_class})`
                : ' · local track IDs'}
              {' · residual'} {observation.marker_tracking.residual_px?.toFixed(2) ?? 'unknown'} px · match margin{' '}
              {observation.marker_tracking.margin_px?.toFixed(2) ?? 'unknown'} px
              {observation.marker_tracking.tracks.map((track) => ` · ${track.id} ${track.state}`).join('')}
            </p>
          )}
          {view === 'observations' && observation?.ball && (
            <p>
              Ball centre ({observation.ball.x.toFixed(1)}, {observation.ball.y.toFixed(1)}) px · radius{' '}
              {observation.ball.radius.toFixed(1)} px · shape score {observation.ball.shape_score.toFixed(2)}
            </p>
          )}
          {view === 'observations' && !!observation?.marker_shapes?.length && (
            <ul aria-label="Unlabelled candidate shapes">
              {observation.marker_shapes.map((shape, number) => (
                <li key={number}>
                  Candidate {number + 1} · area {shape.area_px2.toFixed(1)} px² · elongation{' '}
                  {shape.elongation?.toFixed(2) ?? 'unknown'} · peak luma {shape.peak_luma}
                </li>
              ))}
            </ul>
          )}
          {diagnostic && <p>{diagnostic} · diagnostic only</p>}
          <p>
            Frame {index}
            {frame.original_export_frame_index !== undefined &&
              ` · original frame ${frame.original_export_frame_index}`}
            {' · '}driver {frame.driver_sample?.sample_time_100ns ?? 'unknown'} (100 ns)
            {' · '}callback {frame.driver_sample?.native_callback_qpc_ticks ?? 'unknown'} (QPC ticks)
            {' · '}host {frame.host_timestamp_ns} (ns)
          </p>
          <div className="impact-controls__fields">
            <button disabled={busy} onClick={() => void run(() => download(index, index))}>
              Export current frame
            </button>
            <label>
              Last frame in export
              <input
                type="number"
                min={index}
                max={recording.frames.length - 1}
                value={last}
                onChange={(event) => setLast(Number(event.target.value))}
              />
            </label>
            <button disabled={busy || last < index} onClick={() => void run(() => download(index, last))}>
              Export frame interval
            </button>
            <button disabled={busy} onClick={() => void run(() => download(0, recording.frames.length - 1))}>
              Export complete ZIP
            </button>
          </div>
        </FaceImpactDesktopArea>
      )}
      <FaceImpactDesktopArea page={page} area={['replay', 'calibration']}>
        {error && <p role="alert">{error}</p>}
      </FaceImpactDesktopArea>
    </details>
  );
}
