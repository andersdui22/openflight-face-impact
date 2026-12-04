import { useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

type Candidate = {
  optics: { fit_rms_px: number; held_out_rms_px: number[] };
  geometry: object | null;
  candidate_sha256: string;
};

function frameList(value: string) {
  const values = value.trim().split(/[\s,]+/);
  if (!values.every((part) => /^\d+$/.test(part))) throw new Error('Enter comma-separated frame numbers.');
  return values.map(Number);
}

export function RealShotCalibration({ recordingId, disabled }: { recordingId: string; disabled: boolean }) {
  const [columns, setColumns] = useState('');
  const [rows, setRows] = useState('');
  const [square, setSquare] = useState('');
  const [fit, setFit] = useState('');
  const [validation, setValidation] = useState('');
  const [geometry, setGeometry] = useState('');
  const [candidate, setCandidate] = useState<Candidate | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function fitCandidate() {
    setCandidate(null);
    setError('');
    setBusy(true);
    try {
      const response = await setupRequest('continuous-calibrate', {
        id: recordingId,
        columns: Number(columns),
        rows: Number(rows),
        square_size_mm: Number(square),
        fit_frames: frameList(fit),
        validation_frames: frameList(validation),
        geometry: geometry.trim() ? JSON.parse(geometry) : undefined,
      });
      setCandidate(await response.json());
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
          <button
            onClick={() => {
              const url = URL.createObjectURL(
                new Blob([JSON.stringify(candidate, null, 2)], { type: 'application/json' })
              );
              const anchor = document.createElement('a');
              anchor.href = url;
              anchor.download = `face-impact-${recordingId}-calibration-candidate.json`;
              anchor.click();
              window.setTimeout(() => URL.revokeObjectURL(url), 1000);
            }}
          >
            Export calibration candidate JSON
          </button>
        </>
      )}
    </details>
  );
}
