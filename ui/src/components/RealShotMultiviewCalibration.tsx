import { useState } from 'react';
import { RealShotBoardAnnotation, type AnnotationSplit, type FramePlan } from './RealShotBoardAnnotation';
import { RealShotFaceLandmarkReview } from './RealShotFaceLandmarkReview';
import { RealShotRecordedSurfaceReview } from './RealShotRecordedSurfaceReview';
import type { OpticsCandidate } from './RealShotCalibration';
import { markerAnnotationCoverage } from '../utils/markerAnnotationCoverage';
import { downloadRecordingZip } from '../utils/faceImpactRecordingDownload';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

type Candidate = {
  geometry: {
    marker_ids: string[];
    marker_xyz_board_mm: [number, number, number][];
    marker_quality: {
      marker_id: string;
      held_out_max_error_px: number;
      max_ray_angle_deg: number;
      board_depth_response_mm_per_px?: number | null;
    }[];
    max_distance_from_fit_plane_mm: number;
  };
  physically_validated: false;
};

function usableDepthResponse(value: number | null | undefined): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0;
}

const fileLimit = 64 * 1024;

export function RealShotMultiviewCalibration({
  recordingId,
  frameIndex,
  sessionOptics,
  guidedNavigation = false,
  guidedStartOptics,
  standaloneGuideOptics,
  onMarkerCandidate,
  disabled,
}: {
  recordingId: string;
  frameIndex: number;
  sessionOptics?: OpticsCandidate | null;
  guidedNavigation?: boolean;
  guidedStartOptics?: OpticsCandidate | null;
  standaloneGuideOptics?: readonly OpticsCandidate[];
  disabled: boolean;
  onMarkerCandidate?: (raw: string) => void;
}) {
  const [optics, setOptics] = useState<File | null>(null);
  const [observations, setObservations] = useState<File | null>(null);
  const [collected, setCollected] = useState<AnnotationSplit>({ fit_views: [], validation_views: [] });
  const [assistedHashes, setAssistedHashes] = useState<Set<string>>(() => new Set());
  const [opticsRevision, setOpticsRevision] = useState(0);
  const [source, setSource] = useState<'import' | 'collected'>('import');
  const coverage =
    guidedNavigation && source === 'collected' ? markerAnnotationCoverage(collected, assistedHashes) : null;
  const ready =
    source === 'import'
      ? !!observations
      : (coverage?.ready ?? (collected.fit_views.length >= 3 && collected.validation_views.length >= 2));
  const [rigid, setRigid] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [candidate, setCandidate] = useState<Candidate | null>(null);
  const [fitAttempted, setFitAttempted] = useState(false);

  const [framePlan, setFramePlan] = useState<FramePlan | null>(null);
  const [poseError, setPoseError] = useState('');
  const [beforeRepair, setBeforeRepair] = useState<{ annotations: AnnotationSplit; failure: string } | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');

  const [clubSquareSize, setClubSquareSize] = useState('');
  const squareMm = clubSquareSize === '' ? undefined : Number(clubSquareSize);
  const validSquareMm = squareMm === undefined || (Number.isFinite(squareMm) && squareMm >= 0.1 && squareMm <= 250);

  const [pickedArchive, setPickedArchive] = useState('');
  const chosenArchive = standaloneGuideOptics?.find((row) => row.candidate_sha256 === pickedArchive);
  const guideOptics = pickedArchive ? chosenArchive : guidedStartOptics;

  async function fit() {
    if (!optics || !ready || !rigid || !validSquareMm) return;
    setFitAttempted(true);
    setCandidate(null);
    setError('');
    setBusy(true);
    try {
      if (optics.size > fileLimit || (source === 'import' && observations && observations.size > fileLimit)) {
        throw new Error('Choose JSON files up to 64 KiB each.');
      }
      const annotations = source === 'import' && observations ? JSON.parse(await observations.text()) : collected;
      if (
        Array.isArray(annotations?.validation_views) &&
        annotations.validation_views.some(
          (view: { frame_sha256?: string } | null) => view?.frame_sha256 && assistedHashes.has(view.frame_sha256)
        )
      ) {
        throw new Error('A model-assisted view from this review cannot be used for independent validation.');
      }
      const payload = {
        id: recordingId,
        rigid_board_attachment_confirmed: rigid,
        optics_candidate_json: await optics.text(),
        ...(squareMm !== undefined && { club_board_square_size_mm: squareMm }),
        annotations,
      };
      if (new Blob([JSON.stringify(payload)]).size > 120 * 1024) {
        throw new Error('This fit contains too many annotation bytes. Remove some views before fitting.');
      }
      const response = await setupRequest('multiview-marker-calibration', payload);
      const raw = await response.text();
      setCandidate(JSON.parse(raw));
      if (squareMm === undefined) onMarkerCandidate?.(raw);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Multi-view candidate could not be calculated.');
    } finally {
      setBusy(false);
    }
  }

  async function exportFailure() {
    if (!optics) return;
    setExporting(true);
    setExportError('');
    try {
      await downloadRecordingZip(recordingId, undefined, {
        optics_candidate_json: await optics.text(),
        ...(squareMm !== undefined && { club_board_square_size_mm: squareMm }),
        annotations: source === 'import' && observations ? JSON.parse(await observations.text()) : collected,
        frame_plan: framePlan,
        before_repair: beforeRepair,
        failure: error || poseError || null,
        rigid_board_attachment_confirmed: rigid,
        assisted_frame_hashes: [...assistedHashes],
      });
    } catch (failure) {
      setExportError(failure instanceof Error ? failure.message : 'Calibration diagnostics could not be exported.');
    } finally {
      setExporting(false);
    }
  }

  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(candidate, null, 2)], { type: 'application/json' }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `face-impact-${recordingId}-multiview-marker-candidate.json`;
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <details aria-label="Multi-view marker calibration">
      <summary>Review multi-view marker geometry</summary>
      <section aria-label="Automatic Club Calibration">
        <h3>Automatic Club Calibration</h3>
        <p>
          Reuse matching saved optics if available. Capture a separate clip with the checkerboard rigidly fixed to the
          club. Move and tilt them together while keeping the board and dots visible. Open that clip, then use the frame
          suggestions below and confirm each view. No annotation file is needed.
        </p>
        <p aria-label="Club calibration evidence progress">
          {collected.fit_views.length} fit views · {collected.validation_views.length} independent check views. Each dot
          needs observations in at least 3 fit views and 2 check views.
        </p>
        <p>Marker positions alone do not measure the face centre, outline, or curvature.</p>
      </section>
      <p>
        Use a separate optics candidate fitted in the same camera mode. Record the club and a rigidly attached
        checkerboard together from several angles, with different viewpoints relative to the board. A board behind a
        freely moved club will not work.
      </p>
      <p>
        Import an annotations JSON object with <code>fit_views</code> and <code>validation_views</code> arrays. Each
        view needs <code>index</code> (the original frame index), <code>frame_sha256</code> (payload hash),{' '}
        <code>board_pixels_px</code> (all inner corners as [x,y] pairs in the same physical row-major order), and{' '}
        <code>marker_pixels_px</code> (an object mapping stable IDs to observed [x,y] pixels). Use each physical dot
        consistently across views and omit obscured dots. Each of the four or five dots needs at least three fit and two
        separate held-out views. Never include estimated dot positions.
      </p>
      <div className="impact-controls__fields">
        <label>
          Optics candidate JSON
          <input
            type="file"
            accept=".json,application/json"
            disabled={busy}
            onChange={(e) => {
              setCandidate(null);
              setOptics(e.target.files?.[0] ?? null);
              setFitAttempted(false);
              setFramePlan(null);
              setPoseError('');
              setBeforeRepair(null);
              setOpticsRevision((rev) => rev + 1);
              setCollected({ fit_views: [], validation_views: [] });
            }}
          />
        </label>
        <label>
          View annotations JSON
          <input
            type="file"
            accept=".json,application/json"
            disabled={busy}
            onChange={(e) => {
              setCandidate(null);
              setObservations(e.target.files?.[0] ?? null);
              setSource('import');
            }}
          />
        </label>
        <label>
          <input
            type="checkbox"
            checked={rigid}
            disabled={busy}
            onChange={(e) => {
              setCandidate(null);
              setRigid(e.target.checked);
            }}
          />
          The board was rigidly fixed to the club throughout all views
        </label>
      </div>
      {sessionOptics && (
        <button
          type="button"
          disabled={disabled || busy}
          onClick={() => {
            setCandidate(null);
            setOptics(new File([JSON.stringify(sessionOptics)], 'session-optics.json', { type: 'application/json' }));
            setSource('collected');
            setFitAttempted(false);
            setFramePlan(null);
            setPoseError('');
            setBeforeRepair(null);
            setOpticsRevision((rev) => rev + 1);
            setCollected({ fit_views: [], validation_views: [] });
          }}
        >
          Use matching camera optics
        </button>
      )}
      {!!standaloneGuideOptics?.length && (
        <label>
          Optics for this guide only{' '}
          <select
            value={pickedArchive}
            disabled={disabled || busy || !!optics}
            onChange={(event) => setPickedArchive(event.target.value)}
          >
            <option value="">Use the usual matching optics</option>
            {standaloneGuideOptics.map((row) => (
              <option key={row.candidate_sha256} value={row.candidate_sha256}>
                {String(row.mode.width)} × {String(row.mode.height)} · {String(row.mode.pixel_format)} · source{' '}
                {row.recording_id.slice(0, 8)}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        Measured square size in this club recording (mm)
        <input
          type="number"
          min="0.1"
          max="250"
          step="any"
          value={clubSquareSize}
          placeholder="Use the saved optics board size"
          disabled={disabled || busy}
          onChange={(event) => {
            setClubSquareSize(event.target.value);
            setCandidate(null);
            setError('');
          }}
        />
      </label>
      <p>Measure across several squares on the displayed board. This changes only the club recording scale.</p>
      {!validSquareMm && <p role="alert">Enter a measured square size from 0.1 to 250 mm.</p>}
      <RealShotBoardAnnotation
        clubBoardSquareSizeMm={validSquareMm ? squareMm : undefined}
        key={opticsRevision}
        recordingId={recordingId}
        frameIndex={frameIndex}
        optics={optics}
        guidedNavigation={guidedNavigation}
        allowSupplementalFit={
          !fitAttempted && collected.fit_views.length >= 3 && !!coverage?.markers.some(({ fitNeeded }) => fitNeeded > 0)
        }
        guidedStartOpticsJson={guideOptics ? JSON.stringify(guideOptics) : undefined}
        onGuidedOptics={(file) => {
          setOptics(file);
          setSource('collected');
          setCandidate(null);
        }}
        onPlan={setFramePlan}
        onPoseError={setPoseError}
        onBeforeRepair={(annotations) => setBeforeRepair({ annotations, failure: error || poseError })}
        annotations={collected}
        rigid={rigid}
        assistedHashes={assistedHashes}
        onAssisted={(hashes) => setAssistedHashes((current) => new Set([...current, ...hashes]))}
        seedMarkerIds={source === 'collected' && rigid && candidate ? candidate.geometry.marker_ids : null}
        disabled={disabled || busy || !validSquareMm}
        onChange={(views) => {
          setCollected(views);
          setError('');
          setSource('collected');
          setCandidate(null);
        }}
      />
      {optics && (
        <>
          <button type="button" disabled={disabled || busy || exporting} onClick={() => void exportFailure()}>
            {exporting ? 'Preparing calibration ZIP…' : 'Export calibration diagnostics ZIP'}
          </button>
          <p>Contains the original recording, optics and annotations. Stored locally; share only if intended.</p>
          {exportError && <p role="alert">{exportError}</p>}
        </>
      )}
      {squareMm !== undefined && (
        <p>
          With a separate board scale, marker results are for review only. Do not combine them with face landmarks
          measured at the saved optics board size.
        </p>
      )}
      <RealShotFaceLandmarkReview
        key={`face-${opticsRevision}-${rigid}`}
        recordingId={recordingId}
        frameIndex={frameIndex}
        optics={optics}
        rigid={rigid}
        disabled={disabled || busy || squareMm !== undefined}
      />
      <RealShotRecordedSurfaceReview
        key={`surface-${opticsRevision}-${rigid}`}
        recordingId={recordingId}
        frameIndex={frameIndex}
        optics={optics}
        rigid={rigid}
        disabled={disabled || busy || squareMm !== undefined}
      />
      <label>
        Evidence source
        <select
          value={source}
          disabled={disabled || busy}
          onChange={(e) => {
            setSource(e.target.value === 'collected' ? 'collected' : 'import');
            setCandidate(null);
          }}
        >
          <option value="import">Imported annotations</option>
          <option value="collected">Annotated in this review</option>
        </select>
      </label>
      {coverage && coverage.markers.length > 0 && (
        <section aria-label="Marker evidence before fitting">
          <h4>Marker evidence before fitting</h4>
          <p>Each of the four or five dots needs at least 3 fit views and 2 independent check views.</p>
          {!coverage.independent && <p>Replace repeated or assisted check images with independent originals.</p>}
          {!coverage.completeSet && <p>Record four or five distinct visible marker labels.</p>}
          <ul>
            {coverage.markers.map(({ label, fit, check, fitNeeded, checkNeeded }) => (
              <li key={label}>
                {label}: {fit} fit · {check} check.
                {!!(fitNeeded || checkNeeded) &&
                  ` Needs ${[
                    ...(fitNeeded ? [`${fitNeeded} more fit`] : []),
                    ...(checkNeeded ? [`${checkNeeded} more check`] : []),
                  ].join(' and ')}.`}
              </li>
            ))}
          </ul>
          {coverage.ready ? (
            <p>Ready to run the separate geometry check. Counts alone do not validate the result.</p>
          ) : (
            <p>
              Edit a reviewed frame to mark a clearly visible missing dot, or add another original in the missing role.
              Do not copy a position or reuse a fitting frame for a check.
            </p>
          )}
        </section>
      )}
      <button disabled={disabled || busy || !optics || !ready || !rigid || !validSquareMm} onClick={() => void fit()}>
        {busy ? 'Fitting marker views…' : 'Fit and check multi-view marker candidate'}
      </button>
      {error && <p role="alert">{error}</p>}
      {candidate && (
        <>
          <p role="status">
            {candidate.geometry.marker_ids.length} candidate markers in checkerboard XYZ. No face origin, surface,
            physical impact, or physical precision has been verified.
          </p>
          <ul>
            {candidate.geometry.marker_quality.map((item, index) => (
              <li key={item.marker_id}>
                {item.marker_id}: {candidate.geometry.marker_xyz_board_mm[index].map((x) => x.toFixed(2)).join(', ')} mm
                {' · held-out error at most '}
                {item.held_out_max_error_px.toFixed(2)} px
                {' · fit parallax '}
                {item.max_ray_angle_deg.toFixed(1)}°
                {usableDepthResponse(item.board_depth_response_mm_per_px) &&
                  ` · board-depth sensitivity ${item.board_depth_response_mm_per_px.toFixed(2)} mm/px`}
              </li>
            ))}
          </ul>
          {candidate.geometry.marker_quality.some((item) =>
            usableDepthResponse(item.board_depth_response_mm_per_px)
          ) && (
            <p>
              Depth sensitivity assumes fixed optics and board poses and one pixel of combined fit-view error. It helps
              compare view geometry, not measure physical accuracy.
            </p>
          )}
          <button onClick={download}>Download marker candidate JSON</button>
        </>
      )}
    </details>
  );
}
