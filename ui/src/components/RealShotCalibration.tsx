import { isStaticReviewOptics } from '../utils/staticReviewOptics';
import { useEffect, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

type OpticsImage = { index: number; sha256: string };

export type OpticsCandidate = {
  recording_id: string;
  camera_identity: string;
  mode: Record<string, unknown>;
  view_selection?: { fit_frame_indexes: number[]; validation_frame_indexes: number[]; sampled_frame_count: number };
  fit_images?: OpticsImage[];
  validation_images?: OpticsImage[];
  optics: { fit_rms_px: number; held_out_rms_px: number[] };
  geometry: object | null;
  candidate_sha256: string;
};

function OpticsSourceFrame({ recordingId, image }: { recordingId: string; image: OpticsImage }) {
  const [preview, setPreview] = useState<{ url: string } | { error: string }>();

  useEffect(() => {
    const request = new AbortController();
    let url = '';
    void setupRequest('continuous-frame', { id: recordingId, index: image.index, view: 'raw' }, request.signal)
      .then((response) => response.blob())
      .then((blob) => {
        if (request.signal.aborted) return;
        if (blob.type !== 'image/png' || !blob.size) throw new Error('The saved frame could not be opened.');
        url = URL.createObjectURL(blob);
        setPreview({ url });
      })
      .catch((failure: unknown) => {
        if (!request.signal.aborted) {
          setPreview({ error: failure instanceof Error ? failure.message : 'The saved frame could not be opened.' });
        }
      });
    return () => {
      request.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [recordingId, image.index]);

  if (!preview) return <p aria-live="polite">Loading saved frame {image.index}…</p>;
  if ('error' in preview) return <p role="alert">{preview.error}</p>;
  return (
    <figure>
      <img
        alt={`Original checkerboard frame ${image.index}`}
        src={preview.url}
        style={{ display: 'block', maxWidth: 'min(100%, 36rem)', height: 'auto' }}
      />
      <figcaption>
        Frame {image.index}. Original luminance, without tracking overlays or display enhancement.
      </figcaption>
    </figure>
  );
}

function OpticsViewReview({ candidate }: { candidate: OpticsCandidate }) {
  const [choice, setChoice] = useState('');
  const row = [...(candidate.fit_images ?? []), ...(candidate.validation_images ?? [])].find(
    (image) => String(image.index) === choice
  );
  return (
    <details>
      <summary>Review the saved checkerboard views</summary>
      <p>Fit views were used to calculate the optics. Held-out views were not used to fit them.</p>
      <label>
        Checkerboard source frame
        <select value={choice} onChange={(event) => setChoice(event.target.value)}>
          <option value="">Select a saved frame</option>
          <optgroup label="Fit views">
            {candidate.fit_images?.map((image) => (
              <option key={image.sha256} value={image.index}>
                Fit frame {image.index}
              </option>
            ))}
          </optgroup>
          <optgroup label="Held-out validation views">
            {candidate.validation_images?.map((image, offset) => (
              <option key={image.sha256} value={image.index}>
                Held-out frame {image.index} · {candidate.optics.held_out_rms_px[offset]?.toFixed(2)} px RMS
              </option>
            ))}
          </optgroup>
        </select>
      </label>
      {row && <OpticsSourceFrame key={`${row.index}-${row.sha256}`} recordingId={candidate.recording_id} image={row} />}
    </details>
  );
}

function frameList(value: string) {
  const values = value.trim().split(/[\s,]+/);
  if (!values.every((part) => /^\d+$/.test(part))) throw new Error('Enter comma-separated frame numbers.');
  return values.map(Number);
}

export function RealShotCalibration({
  recordingId,
  disabled,
  frameIndex,
  markerThreshold,
  onCandidate,
  sessionOptics,
  onOpenClubLibrary,
  onSaveStaticOptics,
}: {
  recordingId: string;
  disabled: boolean;
  frameIndex: number;
  markerThreshold: number;
  onCandidate: (value: OpticsCandidate) => void;
  sessionOptics?: OpticsCandidate | null;
  onOpenClubLibrary?: () => void;
  onSaveStaticOptics?: (value: OpticsCandidate) => void;
}) {
  const [columns, setColumns] = useState('');
  const [rows, setRows] = useState('');
  const [square, setSquare] = useState('');
  const [fit, setFit] = useState('');
  const [validation, setValidation] = useState('');
  const [geometry, setGeometry] = useState('');
  const [candidate, setCandidate] = useState<OpticsCandidate | null>(null);
  const [error, setError] = useState('');
  const [savedStandalone, setSavedStandalone] = useState('');
  const [busy, setBusy] = useState(false);
  const [optics, setOptics] = useState<File | null>(null);
  const [boardFrame, setBoardFrame] = useState('');
  const [coplanar, setCoplanar] = useState(false);
  const [scale, setScale] = useState<{
    planar_scale: { marker_xy_mm: [number, number][]; validation_rms_mm: number };
  } | null>(null);

  function download(value: object, suffix: string) {
    const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `face-impact-${recordingId}-${suffix}.json`;
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function estimateScale() {
    if (!optics && !sessionOptics) return;
    setScale(null);
    setError('');
    setBusy(true);
    try {
      if (optics && optics.size > 64 * 1024) throw new Error('Choose an optics candidate file up to 64 KiB.');
      const response = await setupRequest('continuous-setup-reference', {
        id: recordingId,
        index: frameIndex,
        marker_threshold: markerThreshold,
        scale_board_index: Number(boardFrame),
        scale_calibration_json: optics ? await optics.text() : JSON.stringify(sessionOptics),
        reference_is_coplanar: coplanar,
      });
      setScale(await response.json());
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Reference scale could not be estimated.');
    } finally {
      setBusy(false);
    }
  }

  async function fitCandidate(automatic = false) {
    setCandidate(null);
    setSavedStandalone('');
    setError('');
    setBusy(true);
    try {
      const response = await setupRequest('continuous-calibrate', {
        id: recordingId,
        columns: Number(columns),
        rows: Number(rows),
        square_size_mm: Number(square),
        ...(automatic
          ? { auto_select_views: true }
          : { fit_frames: frameList(fit), validation_frames: frameList(validation) }),
        geometry: geometry.trim() ? JSON.parse(geometry) : undefined,
      });
      const result = (await response.json()) as OpticsCandidate;
      setCandidate(result);
      onCandidate(result);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Calibration fit failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details aria-label="Real-shot calibration candidate">
      <summary>Prepare camera and clubface calibration</summary>
      <p>
        Open a separate checkerboard recording made with the same camera, focus and native mode. Select at least 10
        distinct fit views plus 3 separate validation views, varying board position, distance and tilt.
      </p>
      <div className="impact-controls__fields">
        <label>
          Inner corner columns
          <input type="number" min="3" max="20" value={columns} onChange={(e) => setColumns(e.target.value)} />
        </label>
        <label>
          Inner corner rows
          <input type="number" min="3" max="20" value={rows} onChange={(e) => setRows(e.target.value)} />
        </label>
        <label>
          Measured square (mm)
          <input
            type="number"
            min="0.1"
            max="250"
            step="any"
            value={square}
            onChange={(e) => setSquare(e.target.value)}
          />
        </label>
        <label>
          Fit frame indexes
          <input value={fit} onChange={(e) => setFit(e.target.value)} />
        </label>
        <label>
          Held-out frame indexes
          <input value={validation} onChange={(e) => setValidation(e.target.value)} />
        </label>
        <label>
          Measured club geometry JSON (optional)
          <textarea value={geometry} onChange={(e) => setGeometry(e.target.value)} />
        </label>
      </div>
      <p>
        For a planar face, use marker_xy_mm and face_outline_xy_mm. For a curved driver, set surface to curved and
        provide marker_xyz_mm, face_outline_xy_mm, bulge_radius_mm, roll_radius_mm, model_id and evidence_source. Use
        one measured origin, +X toward the toe, +Y toward the crown and +Z out of the face.
      </p>
      <button disabled={disabled || busy || !columns || !rows || !square} onClick={() => void fitCandidate(true)}>
        Find suitable frames and fit optics
      </button>
      <button disabled={disabled || busy} onClick={() => void fitCandidate()}>
        {busy ? 'Fitting checkerboard views…' : 'Fit calibration candidate'}
      </button>
      {error && <p role="alert">{error}</p>}
      {candidate && (
        <>
          <p role="status">
            Fit RMS {candidate.optics.fit_rms_px.toFixed(2)} px · max held-out RMS{' '}
            {Math.max(...candidate.optics.held_out_rms_px).toFixed(2)} px ·{' '}
            {candidate.geometry ? 'measured club geometry supplied' : 'club geometry missing'}. Marker-to-image binding
            and physical impact are not validated.
          </p>
          {candidate.view_selection && (
            <p>
              Sampled {candidate.view_selection.sampled_frame_count} views. Fit frames:{' '}
              {candidate.view_selection.fit_frame_indexes.join(', ')}. Held-out frames:{' '}
              {candidate.view_selection.validation_frame_indexes.join(', ')}.
            </p>
          )}
          {candidate.recording_id === recordingId &&
            !!candidate.fit_images?.length &&
            !!candidate.validation_images?.length && <OpticsViewReview candidate={candidate} />}
          {onOpenClubLibrary && (
            <button type="button" onClick={onOpenClubLibrary}>
              Continue in Club library with these optics
            </button>
          )}
          {onSaveStaticOptics && isStaticReviewOptics(candidate) && (
            <button
              type="button"
              disabled={disabled || busy}
              onClick={() => {
                try {
                  onSaveStaticOptics(candidate);
                  setError('');
                  setSavedStandalone('Optics saved independently for static review on this computer.');
                } catch (failure) {
                  setSavedStandalone('');
                  setError(failure instanceof Error ? failure.message : 'Camera optics could not be saved.');
                }
              }}
            >
              Save optics for static camera review
            </button>
          )}
          {savedStandalone && <p aria-live="polite">{savedStandalone}</p>}
          <button onClick={() => download(candidate, 'calibration-candidate')}>
            Export calibration candidate JSON
          </button>
        </>
      )}
      <details>
        <summary>Scale a planar dot reference with a measured board</summary>
        <p>
          In one setup recording, show the measured board, then replace it with the club without moving the camera. Use
          a jig to keep the flat club dots in the same plane and within the former board footprint. Select the club
          frame in replay ({frameIndex}). Do not use this for curved faces.
        </p>
        {sessionOptics && <p>Reuses compatible saved or newly fitted camera optics unless you choose a file.</p>}
        <details>
          <summary>Optional optics file instead of the in-app fit</summary>
          <label>
            Optics candidate for this camera and mode
            <input
              type="file"
              accept=".json,application/json"
              onChange={(e) => setOptics(e.target.files?.[0] ?? null)}
            />
          </label>
        </details>
        <label>
          Board frame index
          <input type="number" min="0" value={boardFrame} onChange={(e) => setBoardFrame(e.target.value)} />
        </label>
        <label>
          <input type="checkbox" checked={coplanar} onChange={(e) => setCoplanar(e.target.checked)} />I physically
          placed the dots on the board plane and kept the camera fixed.
        </label>
        <button
          disabled={disabled || busy || (!optics && !sessionOptics) || !coplanar || boardFrame === ''}
          onClick={() => void estimateScale()}
        >
          Estimate planar marker scale
        </button>
        {scale && (
          <>
            <p role="status">
              {scale.planar_scale.marker_xy_mm.length} marker coordinates in the board plane. Held-out chart RMS{' '}
              {scale.planar_scale.validation_rms_mm.toFixed(2)} mm. Not a calibrated face center or a physical impact
              result.
            </p>
            <button onClick={() => download(scale, 'planar-reference')}>Export planar reference JSON</button>
          </>
        )}
      </details>
    </details>
  );
}
