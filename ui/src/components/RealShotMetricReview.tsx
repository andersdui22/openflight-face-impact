import { useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

type Point = [number, number];
type Impact = { x_mm: number; y_mm: number; radial_mm: number; x_bounds_mm: Point; y_bounds_mm: Point };
type Review = {
  status: string;
  calibration_id: string;
  club_model_id: string;
  departure_bracket_indexes: Point;
  outline_xy_mm: Point[] | null;
  impact: Impact | null;
};

function diagram(outline: Point[], impact: Impact) {
  const scale = 45 / Math.max(1, ...outline.flat().map(Math.abs));
  const xy = ([x, y]: Point) => [64 + x * scale, 52 - y * scale];
  const [x, y] = xy([impact.x_mm, impact.y_mm]);
  const [left, top] = xy([impact.x_bounds_mm[0], impact.y_bounds_mm[1]]);
  const [right, bottom] = xy([impact.x_bounds_mm[1], impact.y_bounds_mm[0]]);
  return (
    <svg viewBox="0 0 128 104" width="220" role="img" aria-label="Estimated clubface impact and uncertainty bounds">
      <polygon points={outline.map((point) => xy(point).join(',')).join(' ')} fill="none" stroke="currentColor" />
      <line x1="64" y1="52" x2={x} y2={y} stroke="currentColor" strokeDasharray="2 2" />
      <rect x={left} y={top} width={right - left} height={bottom - top} fill="none" stroke="currentColor" />
      <circle cx="64" cy="52" r="1.5" fill="currentColor" />
      <circle cx={x} cy={y} r="2.5" fill="var(--color-accent)" />
    </svg>
  );
}

export function RealShotMetricReview({ recordingId }: { recordingId: string }) {
  const [file, setFile] = useState<File | null>(null);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [rejected, setRejected] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const latest = reviews.at(-1);
  const group = latest
    ? reviews.filter(
        (entry) => entry.calibration_id === latest.calibration_id && entry.club_model_id === latest.club_model_id
      )
    : [];
  const centers = group.flatMap(({ impact }) => (impact ? [impact] : []));
  const mean = centers.length
    ? centers.reduce(([x, y], entry) => [x + entry.x_mm / centers.length, y + entry.y_mm / centers.length], [0, 0])
    : null;
  const spread =
    mean && centers.length > 1
      ? Math.sqrt(
          centers.reduce((sum, entry) => sum + (entry.x_mm - mean[0]) ** 2 + (entry.y_mm - mean[1]) ** 2, 0) /
            centers.length
        )
      : null;
  async function review() {
    if (!file) return;
    setBusy(true);
    setRejected(false);
    setError('');
    try {
      if (file.size > 64 * 1024) throw new Error('Choose a contact evidence file up to 64 KiB.');
      const evidence = JSON.parse(await file.text());
      const response = await setupRequest('continuous-impact-review', { id: recordingId, evidence });
      const result: Review = await response.json();
      if (!result.impact) setRejected(true);
      else {
        const key = (entry: Review) =>
          JSON.stringify([entry.calibration_id, entry.club_model_id, entry.departure_bracket_indexes]);
        setReviews((older) => [...older.filter((entry) => key(entry) !== key(result)), result]);
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Contact review failed.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <details aria-label="Calibrated contact evidence review">
      <summary>Review calibrated contact evidence</summary>
      <p>
        Requires independent calibrated 3D pose and ball evidence for the original frames. Ordinary 2D replay cannot
        supply this yet.
      </p>
      <label>
        Calibrated contact evidence JSON
        <input
          type="file"
          accept=".json,application/json"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
      </label>
      <button disabled={!file || busy} onClick={() => void review()}>
        Review candidate impact
      </button>
      {error && <p role="alert">{error}</p>}
      {rejected && <p role="status">No supported metric impact: contact evidence is insufficient.</p>}
      {!rejected && !error && latest?.impact && latest.outline_xy_mm && (
        <>
          <p>Estimated from supplied calibrated evidence. Not physically validated.</p>
          {diagram(latest.outline_xy_mm, latest.impact)}
          <p>
            {latest.impact.radial_mm.toFixed(1)} mm from face center; box shows variation across supplied hypotheses.
          </p>
          {mean && (
            <p>
              {centers.length} reviewed shot(s) with this calibration · mean X/Y{' '}
              {mean.map((v) => v.toFixed(1)).join(', ')} mm
              {spread != null && ` · RMS spread ${spread.toFixed(1)} mm`}
            </p>
          )}
        </>
      )}
    </details>
  );
}
