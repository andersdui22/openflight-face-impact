import { useEffect, useRef, useState } from 'react';
import type { BoundStudioSole } from '../services/clubStudioMesh';
import { useDragScroll } from '../hooks/useDragScroll';
import { useSyntheticMotionStore } from '../stores/useSyntheticMotionStore';
import { FaceImpactDesktopArea, type FaceImpactPage } from './FaceImpactDesktopArea';
import { FaceImpactCameraPreview, type PreviewState } from './FaceImpactCameraPreview';
import { FaceImpactCameraSetup, type CameraDiagnostics } from './FaceImpactCameraSetup';
import type { LiveCaptureWindow, LiveInputDiagnostics } from './FaceImpactAutomaticShots';
import { FaceImpactContinuousRecording } from './FaceImpactContinuousRecording';
import { FaceImpactSessionDemo, type DemoShot } from './FaceImpactSessionDemo';
import { FaceImpactShotCapture } from './FaceImpactShotCapture';
import { OfflineImpactReview } from './OfflineImpactReview';
import { SyntheticFaceImpactDemo } from './SyntheticFaceImpactDemo';
import { SyntheticMotionDiagnostics } from './SyntheticMotionDiagnostics';
import { LazyRealShotClubStudio } from './LazyRealShotClubStudio';
import { DesktopStartupDiagnostics } from './DesktopStartupDiagnostics';
import { LiveDetectionSettingsForm } from './LiveDetectionSettingsForm';
import {
  defaultCaptureFrames,
  readCaptureFrameWindow,
  saveCaptureFrameWindow,
  validCaptureFrameWindow,
} from '../utils/liveCaptureWindowPreference';
import { readLiveDetection } from '../utils/liveDetectionSettings';
import './faceImpactDesktop.css';

const artSideKey = 'openflight.face-impact.club-artwork-side.v1';

const pages: { id: FaceImpactPage; label: string; detail: string }[] = [
  { id: 'live', label: 'Live training', detail: 'Start once. Keep hitting while OpenFlight records each shot.' },
  { id: 'history', label: 'Shot history', detail: 'Review saved shots and recover excluded registrations.' },
  { id: 'stats', label: 'Statistics & heatmaps', detail: 'Compare sessions, players and clubs with compatible data.' },
  { id: 'replay', label: 'Replay & recordings', detail: 'Record, import, replay and export original shot frames.' },
  { id: 'camera', label: 'Camera setup', detail: 'Select the camera and its native recording mode.' },
  { id: 'vision', label: 'Image quality & profiles', detail: 'Tune exposure, viewing filters and camera presets.' },
  { id: 'calibration', label: 'Calibration', detail: 'Review camera optics, marker geometry and contact evidence.' },
  { id: 'players', label: 'Players', detail: 'Manage each player’s bag or switch to a guest.' },
  { id: 'clubs', label: 'Club library', detail: 'Manage club references, marker profiles and measured setup.' },
  { id: 'studio', label: '3D Club Studio', detail: 'Inspect and annotate an optional club model.' },
  { id: 'settings', label: 'Settings', detail: 'Change general preferences and app settings.' },
  {
    id: 'recording',
    label: 'Recording & trigger',
    detail: 'Set the automatic capture window and choose whether to retain raw clips.',
  },
  { id: 'diagnostics', label: 'Diagnostics', detail: 'Inspect acquisition, timing and synthetic test tools.' },
];

const groups: { id: string; label: string; views: FaceImpactPage[]; icon: string }[] = [
  {
    id: 'live',
    label: 'Live training',
    views: ['live'],
    icon: 'M12 2v3m0 14v3M2 12h3m14 0h3m-4 0a6 6 0 1 1-12 0 6 6 0 0 1 12 0Z',
  },
  { id: 'stats', label: 'Statistics', views: ['stats'], icon: 'M4 20V4m0 16h16M8 16v-4m4 4V8m4 8V5' },
  { id: 'records', label: 'History & replay', views: ['history', 'replay'], icon: 'M5 5h14v14H5z M10 9l5 3-5 3z' },
  { id: 'clubs', label: 'My clubs', views: ['clubs', 'studio'], icon: 'M19 3 9 16m0 0-5 1-1 4h6l2-4z' },
  {
    id: 'players',
    label: 'Players',
    views: ['players'],
    icon: 'M12 4a3 3 0 1 1 0 6 3 3 0 0 1 0-6Zm-6 15a6 6 0 0 1 12 0',
  },
  {
    id: 'settings',
    label: 'Settings',
    views: ['settings', 'camera', 'vision', 'calibration', 'recording', 'diagnostics'],
    icon: 'M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4m-6 2v4',
  },
];

export function FaceImpactDesktop({
  connected,
  onExit,
  onPreferences,
}: {
  connected: boolean;
  onExit: () => void;
  onPreferences: () => void;
}) {
  const [page, setPage] = useState<FaceImpactPage>('live');
  const [fullScreen, setFullScreen] = useState(false);
  useEffect(() => {
    const next = () => setFullScreen(Boolean(document.fullscreenElement));
    document.addEventListener('fullscreenchange', next);
    return () => document.removeEventListener('fullscreenchange', next);
  }, []);
  const [backendStartup, setBackendStartup] =
    useState<Awaited<ReturnType<NonNullable<NonNullable<Window['openFlightDesktop']>['readBackendStartup']>>>>(null);
  useEffect(() => {
    const read = window.openFlightDesktop?.readBackendStartup;
    if (!read) return;
    let active = true;
    const poll = () =>
      void read()
        .then((value) => {
          if (active) setBackendStartup(value);
        })
        .catch(() => undefined);
    poll();
    const timer = window.setInterval(poll, 750);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);
  const [studioSole, setStudioSole] = useState<BoundStudioSole>();
  const [studioVisited, setStudioVisited] = useState(false);
  const [artSide, setArtSide] = useState<'left' | 'right'>(() => {
    try {
      return localStorage.getItem(artSideKey) === 'left' ? 'left' : 'right';
    } catch {
      return 'right';
    }
  });
  const [artSaveError, setArtSaveError] = useState(false);
  const current = pages.find((item) => item.id === page)!;
  const group = groups.find((item) => item.views.includes(page))!;
  const navigation = useRef<HTMLElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const navigationDrag = useDragScroll(navigation);
  const contentDrag = useDragScroll(content);
  const [captureWindow, setCaptureWindow] = useState<LiveCaptureWindow | undefined>(readCaptureFrameWindow);
  const [windowNotSaved, setWindowNotSaved] = useState(false);
  const [liveDetection, setLiveDetection] = useState(readLiveDetection);
  const [retentionLimit, setRetentionLimit] = useState<number>();
  const [diagnosticLimit, setDiagnosticLimit] = useState<number>();
  const [inputDiagnostics, setInputDiagnostics] = useState<LiveInputDiagnostics>();
  const [diagnostics, setDiagnostics] = useState<CameraDiagnostics | null>(null);
  const [previewState, setPreviewState] = useState<PreviewState>('on');
  const [demo, setDemo] = useState(false);
  const [demoShots, setDemoShots] = useState<DemoShot[]>([]);
  const motion = useSyntheticMotionStore((state) => state.payload);
  const liveCamera =
    diagnostics?.identity?.status === 'handle_match' && diagnostics.identity.opened && diagnostics.native_mode
      ? { identity: diagnostics.identity.opened, mode: diagnostics.native_mode }
      : undefined;

  const backupCameraReady =
    !!liveCamera &&
    diagnostics?.identity?.backend === 'media_foundation' &&
    diagnostics.identity.selected === liveCamera.identity &&
    !diagnostics.last_error &&
    diagnostics.delivered_size?.[0] === liveCamera.mode.width &&
    diagnostics.delivered_size?.[1] === liveCamera.mode.height;

  function select(next: FaceImpactPage) {
    if (page === next) return;
    if (content.current) content.current.scrollTop = 0;
    if (next === 'studio') setStudioVisited(true);
    setPage(next);
  }

  return (
    <section className="impact-desktop" aria-label="Face Impact workspace" data-active-page={page}>
      <aside className="impact-desktop__sidebar">
        <div className="impact-desktop__brand">
          OpenFlight <span>FACE IMPACT</span>
        </div>
        <nav
          ref={navigation}
          {...navigationDrag}
          onPointerDown={(event) => {
            if (event.pointerType === 'mouse') navigationDrag.onPointerDown(event);
          }}
          aria-label="Face Impact navigation"
        >
          {groups.map(({ id, label, views, icon }) => (
            <button
              type="button"
              key={id}
              data-impact-group={id}
              aria-current={group.id === id ? 'page' : undefined}
              onClick={() => select(views[0])}
            >
              <svg
                aria-hidden="true"
                viewBox="0 0 24 24"
                width="21"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.65"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d={icon} />
              </svg>
              <span>{label}</span>
            </button>
          ))}
        </nav>
        <button type="button" className="panel-footer__power impact-desktop__exit" onClick={onExit}>
          Exit OpenFlight
        </button>
      </aside>

      <div className="impact-desktop__workspace">
        <header className="impact-desktop__heading">
          <div>
            <h1>{current.label}</h1>
            <p>{current.detail}</p>
          </div>
          <div className="impact-desktop__status">
            <span
              aria-label={connected ? 'Server connected' : 'Server disconnected'}
              className="impact-desktop__connection"
            >
              {connected
                ? 'Backend connected'
                : backendStartup?.phase === 'starting'
                  ? `Starting backend · ${Math.floor(backendStartup.elapsedMs / 1000)} / ${Math.ceil(backendStartup.timeoutMs / 1000)} s`
                  : backendStartup?.phase === 'retrying'
                    ? 'Retrying backend connection'
                    : 'Backend disconnected'}
            </span>
            <span>
              {liveCamera
                ? 'Camera connected'
                : backendStartup?.phase === 'starting' || backendStartup?.phase === 'retrying'
                  ? 'Camera scan available after backend startup'
                  : 'Camera offline'}
            </span>
            {page === 'live' && (
              <button
                type="button"
                className="impact-desktop__fullscreen"
                onClick={() => {
                  const action = fullScreen ? document.exitFullscreen() : document.documentElement.requestFullscreen();
                  void action.catch(() => setFullScreen(Boolean(document.fullscreenElement)));
                }}
              >
                {fullScreen ? 'Exit full screen' : 'Full screen'}
              </button>
            )}
          </div>
        </header>

        {group.views.length > 1 && (
          <nav className="impact-desktop__section-nav" aria-label="Face Impact section">
            {group.views.map((id) => (
              <button
                type="button"
                key={id}
                data-impact-page={id}
                aria-current={page === id ? 'page' : undefined}
                onClick={() => select(id)}
              >
                {pages.find((item) => item.id === id)?.label}
              </button>
            ))}
          </nav>
        )}
        <div ref={content} {...contentDrag} className="impact-desktop__content">
          <FaceImpactCameraSetup
            page={page}
            diagnostics={diagnostics}
            previewState={previewState}
            backendGeneration={backendStartup?.backendGeneration}
          />
          <div className={page === 'live' ? 'impact-desktop__live' : 'impact-desktop__columns'}>
            <div
              className="impact-desktop__operations"
              hidden={['camera', 'vision', 'studio', 'settings', 'recording', 'diagnostics'].includes(page)}
            >
              <FaceImpactContinuousRecording
                liveCamera={liveCamera}
                backupCameraReady={backupCameraReady}
                page={page}
                artworkSide={artSide}
                captureWindow={captureWindow}
                liveDetection={liveDetection}
                retentionLimit={retentionLimit}
                diagnosticLimit={diagnosticLimit}
                onChangeDiagnosticLimit={setDiagnosticLimit}
                onDiagnosticStarted={() => setDiagnosticLimit(undefined)}
                onRetentionStarted={() => setRetentionLimit(undefined)}
                onChangeRetention={setRetentionLimit}
                onOpenHistory={() => select('history')}
                onOpenSavedReplay={() => select('replay')}
                onOpenSetup={select}
                onInputDiagnostics={page === 'diagnostics' ? setInputDiagnostics : undefined}
                studioSole={studioSole}
                onRemoveStudioSole={() => setStudioSole(undefined)}
              />
            </div>
            <div className="impact-desktop__preview" hidden={!['camera', 'vision', 'calibration'].includes(page)}>
              <FaceImpactCameraPreview
                page={page === 'live' ? 'diagnostics' : page}
                onDiagnostics={setDiagnostics}
                previewState={previewState}
                onPreviewState={setPreviewState}
              />
            </div>
          </div>
          <FaceImpactDesktopArea page={page} area="replay">
            <FaceImpactShotCapture visible={page === 'replay'} />
            <OfflineImpactReview />
          </FaceImpactDesktopArea>
          <FaceImpactDesktopArea page={page} area="stats">
            <FaceImpactSessionDemo enabled={demo} setEnabled={setDemo} shots={demoShots} setShots={setDemoShots} />
            {demo && demoShots.length > 0 && (
              <svg
                className="impact-desktop__demo-map"
                viewBox="0 0 300 180"
                role="img"
                aria-label="Simulated impact map, demo only"
              >
                <rect
                  x="30"
                  y="20"
                  width="240"
                  height="140"
                  rx="28"
                  fill="var(--color-surface)"
                  stroke="currentColor"
                />
                <path d="M150 20V160 M30 90H270" stroke="currentColor" strokeDasharray="4 4" />
                {demoShots.map(({ id, x, y }) => (
                  <circle key={id} cx={150 + x * 4} cy={90 - y * 4} r="5" fill="var(--color-accent)">
                    <title>{'Simulated shot ' + id + ': ' + x + ', ' + y + ' mm'}</title>
                  </circle>
                ))}
              </svg>
            )}
          </FaceImpactDesktopArea>
          <FaceImpactDesktopArea page={page} area="studio">
            {studioVisited && <LazyRealShotClubStudio onGroundSole={setStudioSole} />}
          </FaceImpactDesktopArea>
          <FaceImpactDesktopArea page={page} area="settings">
            <button type="button" className="impact-desktop__preferences" onClick={onPreferences}>
              Application preferences
            </button>
            <section className="impact-controls" aria-label="Club illustration preferences">
              <h2>Club illustration</h2>
              <label>
                Illustration handedness
                <select
                  value={artSide}
                  onChange={(event) => {
                    const value = event.target.value === 'left' ? 'left' : 'right';
                    setArtSide(value);
                    try {
                      localStorage.setItem(artSideKey, value);
                      setArtSaveError(false);
                    } catch {
                      setArtSaveError(true);
                    }
                  }}
                >
                  <option value="right">Right-handed</option>
                  <option value="left">Left-handed</option>
                </select>
              </label>
              <p>
                Mirrors only the club illustration. Calibration, measurement coordinates and all saved results stay
                unchanged.
              </p>
              {artSaveError && <p role="status">Preference applied for this session; it could not be saved.</p>}
            </section>
          </FaceImpactDesktopArea>
          <FaceImpactDesktopArea page={page} area="recording">
            <LiveDetectionSettingsForm settings={liveDetection} onChange={setLiveDetection} />
            <details className="impact-controls">
              <summary>Advanced automatic recording window</summary>
              <p>
                By default, analyze up to 20 camera frames before shot confirmation, the confirmation frame, and the
                next 20 frames. Large camera modes may use a shorter default. Changes take effect the next time
                automatic shots start. Normal training does not save raw frames.
              </p>
              <form
                className="impact-controls__fields"
                onSubmit={(event) => {
                  event.preventDefault();
                  const data = new FormData(event.currentTarget);
                  const window = { pre_frames: Number(data.get('pre')), post_frames: Number(data.get('post')) };
                  if (!validCaptureFrameWindow(window)) return;
                  setCaptureWindow(window);
                  setWindowNotSaved(!saveCaptureFrameWindow(window));
                }}
                onReset={(event) => {
                  event.preventDefault();
                  setCaptureWindow(undefined);
                  setWindowNotSaved(!saveCaptureFrameWindow());
                  const fields = event.currentTarget.elements;
                  (fields.namedItem('pre') as HTMLInputElement).value = String(defaultCaptureFrames);
                  (fields.namedItem('post') as HTMLInputElement).value = String(defaultCaptureFrames);
                }}
              >
                <label>
                  Frames before confirmation
                  <input
                    type="number"
                    name="pre"
                    min={7}
                    max={120}
                    step={1}
                    defaultValue={captureWindow?.pre_frames ?? defaultCaptureFrames}
                    required
                  />
                </label>
                <label>
                  Frames after confirmation
                  <input
                    type="number"
                    name="post"
                    min={3}
                    max={120}
                    step={1}
                    defaultValue={captureWindow?.post_frames ?? defaultCaptureFrames}
                    required
                  />
                </label>
                <button type="submit">Use this window</button>
                <button type="reset">Use default window</button>
                <output>
                  {captureWindow
                    ? `Next start: ${captureWindow.pre_frames} before and ${captureWindow.post_frames} after confirmation.`
                    : 'Next start: use the default window.'}
                </output>
                {windowNotSaved && (
                  <p role="status">This window was applied for this session, but could not be saved.</p>
                )}
              </form>
            </details>
            <section className="impact-controls" aria-label="Candidate diagnostics">
              <h2>Candidate diagnostics</h2>
              <p>
                Opt in for one run to keep original frames and the decisions for accepted and rejected candidates.
                Diagnostic recordings can be reviewed and exported in Replay without entering the shot statistics.
                Normal training does not save these frames.
              </p>
              <form
                className="impact-controls__fields"
                onSubmit={(event) => {
                  event.preventDefault();
                  setDiagnosticLimit(Number(new FormData(event.currentTarget).get('limit')));
                }}
                onReset={() => setDiagnosticLimit(undefined)}
              >
                <label>
                  Diagnostic storage limit per run (MiB)
                  <input type="number" name="limit" min={1} max={4096} step={1} defaultValue={256} required />
                </label>
                <button type="submit">Record candidate originals on next start</button>
                <button type="reset">Do not record candidate originals</button>
                <output>
                  {diagnosticLimit
                    ? `Next start: candidate diagnostics limited to ${diagnosticLimit} MiB.`
                    : 'Next start: candidate diagnostics off.'}
                </output>
              </form>
            </section>
            <section className="impact-controls" aria-label="Original shot clips">
              <h2>Original shot clips</h2>
              <p>
                Normal training saves results only. Opt in before starting automatic shots to keep unmodified frames for
                replay and export. The configured limit applies to each run. Existing recordings are never deleted.
              </p>
              <form
                className="impact-controls__fields"
                onSubmit={(event) => {
                  event.preventDefault();
                  setRetentionLimit(Number(new FormData(event.currentTarget).get('limit')));
                }}
                onReset={() => setRetentionLimit(undefined)}
              >
                <label>
                  Clip storage limit per run (MiB)
                  <input type="number" name="limit" min={1} max={4096} step={1} defaultValue={512} required />
                </label>
                <button type="submit">Keep clips on next start</button>
                <button type="reset">Use normal training</button>
                <output>
                  {retentionLimit
                    ? `Next start: keep original clips, up to ${retentionLimit} MiB in this run.`
                    : 'Next start: do not save original clips.'}
                </output>
              </form>
            </section>
          </FaceImpactDesktopArea>
          <FaceImpactDesktopArea page={page} area="diagnostics">
            <details className="impact-controls">
              <summary>Automatic shot input diagnostics</summary>
              {inputDiagnostics ? (
                <>
                  <dl aria-label="Automatic shot input counters">
                    <dt>Offered to the live tracker / observed</dt>
                    <dd>
                      {inputDiagnostics.offered_frames} / {inputDiagnostics.observed_frames}
                    </dd>
                    <dt>Skipped by the live processing queue</dt>
                    <dd>{inputDiagnostics.queue_skipped_frames}</dd>
                    <dt>Repeated recent luminance</dt>
                    <dd>{inputDiagnostics.repeated_luma_frames}</dd>
                    <dt>Missing delivery numbers before the queue</dt>
                    <dd>
                      {inputDiagnostics.comparable_sequence_pairs > 0
                        ? inputDiagnostics.unseen_delivery_numbers
                        : 'Not available'}
                    </dd>
                    <dt>Reported discontinuities / non-forward sequence numbers</dt>
                    <dd>
                      {inputDiagnostics.driver_discontinuities} / {inputDiagnostics.nonforward_sequences}
                    </dd>
                    <dt>Interrupted capture windows / overlapping departures</dt>
                    <dd>
                      {inputDiagnostics.interrupted_windows} / {inputDiagnostics.overlapping_departures}
                    </dd>
                  </dl>
                  {inputDiagnostics.processing && (
                    <dl aria-label="Automatic shot processing timings">
                      <dt>Observed peak detector queue depth</dt>
                      <dd>{inputDiagnostics.processing.detector_queue_peak} frames</dd>
                      {[
                        { label: 'Detector per frame', sample: inputDiagnostics.processing.detector },
                        {
                          label: 'Analysis and saving per candidate',
                          sample: inputDiagnostics.processing.analysis_and_save,
                        },
                      ].map(({ label, sample }) => {
                        const format = (ns: number | null) => (ns === null ? '—' : `${(ns / 1e6).toFixed(2)} ms`);
                        return (
                          <div key={label}>
                            <dt>{label}</dt>
                            <dd>
                              {sample.samples} recent samples · mean {format(sample.mean_ns)} · p95{' '}
                              {format(sample.p95_ns)} · maximum {format(sample.max_ns)}
                            </dd>
                          </div>
                        );
                      })}
                    </dl>
                  )}
                  <p>
                    Readout sequence numbers are not sensor exposure numbers. Repeated luminance does not establish
                    repeated native payloads or an exact exposure time.
                  </p>
                </>
              ) : (
                <p>No automatic shot input diagnostics yet. Start automatic shots to measure live intake.</p>
              )}
            </details>
            <DesktopStartupDiagnostics />
            <details className="impact-controls" open>
              <summary>Synthetic impact demo</summary>
              <SyntheticFaceImpactDemo />
            </details>
            <details className="impact-controls" aria-label="Advanced synthetic motion diagnostics">
              <summary>Advanced diagnostics · synthetic motion (developer tools)</summary>
              <SyntheticMotionDiagnostics payload={motion} />
            </details>
          </FaceImpactDesktopArea>
        </div>
      </div>
    </section>
  );
}
