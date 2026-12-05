import { useRef, useState, type ReactNode } from 'react';
import { useDragScroll } from '../hooks/useDragScroll';
import { useSyntheticMotionStore } from '../stores/useSyntheticMotionStore';
import { FaceImpactDesktopArea, type FaceImpactPage } from './FaceImpactDesktopArea';
import { FaceImpactCameraPreview, type PreviewState } from './FaceImpactCameraPreview';
import { FaceImpactCameraSetup, type CameraDiagnostics } from './FaceImpactCameraSetup';
import { FaceImpactContinuousRecording } from './FaceImpactContinuousRecording';
import { FaceImpactSessionDemo, type DemoShot } from './FaceImpactSessionDemo';
import { FaceImpactShotCapture } from './FaceImpactShotCapture';
import { FaceImpactControls } from './FaceImpactControls';
import { OfflineImpactReview } from './OfflineImpactReview';
import { SyntheticFaceImpactDemo } from './SyntheticFaceImpactDemo';
import { SyntheticMotionDiagnostics } from './SyntheticMotionDiagnostics';
import RealShotClubStudio from './RealShotClubStudio';
import './faceImpactDesktop.css';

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
  { id: 'diagnostics', label: 'Diagnostics', detail: 'Inspect acquisition, timing and synthetic test tools.' },
];

export function FaceImpactDesktop({
  connected,
  onExit,
  extras,
}: {
  connected: boolean;
  onExit: () => void;
  extras: Partial<Record<FaceImpactPage, ReactNode>>;
}) {
  const [page, setPage] = useState<FaceImpactPage>('live');
  const current = pages.find((item) => item.id === page)!;
  const navigation = useRef<HTMLElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const navigationDrag = useDragScroll(navigation);
  const contentDrag = useDragScroll(content);
  const [diagnostics, setDiagnostics] = useState<CameraDiagnostics | null>(null);
  const [previewState, setPreviewState] = useState<PreviewState>('on');
  const [demo, setDemo] = useState(false);
  const [demoShots, setDemoShots] = useState<DemoShot[]>([]);
  const motion = useSyntheticMotionStore((state) => state.payload);
  const liveCamera =
    diagnostics?.identity?.status === 'handle_match' && diagnostics.identity.opened && diagnostics.native_mode
      ? { identity: diagnostics.identity.opened, mode: diagnostics.native_mode }
      : undefined;

  function select(next: FaceImpactPage) {
    if (page === next) return;
    if (content.current) content.current.scrollTop = 0;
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
          {pages.map(({ id, label }) => (
            <button
              type="button"
              key={id}
              data-impact-page={id}
              aria-current={page === id ? 'page' : undefined}
              onClick={() => select(id)}
            >
              {label}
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
              {connected ? 'Backend connected' : 'Backend disconnected'}
            </span>
            <span>{liveCamera ? 'Native USB camera' : 'Check Camera setup for device status'}</span>
          </div>
        </header>

        <div ref={content} {...contentDrag} className="impact-desktop__content">
          <div className={page === 'live' ? 'impact-desktop__live' : 'impact-desktop__columns'}>
            <div
              className="impact-desktop__operations"
              hidden={['camera', 'vision', 'studio', 'settings', 'diagnostics'].includes(page)}
            >
              <FaceImpactContinuousRecording liveCamera={liveCamera} page={page} />
            </div>
            <div className="impact-desktop__preview" hidden={!['live', 'camera', 'vision'].includes(page)}>
              <FaceImpactCameraPreview
                page={page}
                onDiagnostics={setDiagnostics}
                previewState={previewState}
                onPreviewState={setPreviewState}
              />
            </div>
          </div>
          <FaceImpactCameraSetup page={page} diagnostics={diagnostics} previewState={previewState} />
          <FaceImpactDesktopArea page={page} area="replay">
            <FaceImpactShotCapture />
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
            <RealShotClubStudio />
          </FaceImpactDesktopArea>
          <FaceImpactDesktopArea page={page} area="settings">
            <FaceImpactControls />
          </FaceImpactDesktopArea>
          <FaceImpactDesktopArea page={page} area="diagnostics">
            <details className="impact-controls" open>
              <summary>Synthetic impact demo</summary>
              <SyntheticFaceImpactDemo />
            </details>
            <details className="impact-controls" aria-label="Advanced synthetic motion diagnostics">
              <summary>Advanced diagnostics · synthetic motion (developer tools)</summary>
              <SyntheticMotionDiagnostics payload={motion} />
            </details>
          </FaceImpactDesktopArea>
          {pages.map(({ id }) => (
            <FaceImpactDesktopArea key={id} page={page} area={id}>
              {extras[id]}
            </FaceImpactDesktopArea>
          ))}
        </div>
      </div>
    </section>
  );
}
