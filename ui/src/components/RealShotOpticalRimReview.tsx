import { useState, type FormEvent } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

type Mode = Record<string, unknown> & { width: number; height: number };
type Frame = { index: number; sha256?: string };
type Endpoint = {
  index: number;
  sha256: string;
  status: string;
  reason: string | null;
  roi_xyxy: [number, number, number, number];
  samples_xy_px: [number, number][];
  original_png_base64: string;
};
type Review = {
  recording_id: string;
  status: string;
  endpoints: [Endpoint, Endpoint];
  physically_validated: false;
};

function numbers(raw: FormDataEntryValue | null, length: number) {
  const parts = String(raw ?? '')
    .trim()
    .split(/[\s,]+/)
    .filter(Boolean);
  const values = parts.map(Number);
  if (values.length !== length || !values.every(Number.isFinite)) {
    throw new Error(`Enter ${length} finite numbers in each review field as shown.`);
  }
  return values;
}

export function RealShotOpticalRimReview({ recording }: { recording: { id: string; mode: Mode; frames: Frame[] } }) {
  const [result, setResult] = useState<Review | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const { width, height } = recording.mode;

  async function inspect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setResult(null);
    setError('');
    setBusy(true);
    try {
      const [left] = numbers(fields.get('first'), 1);
      const entries = recording.frames.slice(left, left + 2);
      if (!Number.isInteger(left) || left < 0 || entries.length !== 2) {
        throw new Error('Choose a first frame which has a next saved frame.');
      }
      if (entries.some((entry) => !entry.sha256)) throw new Error('The original frame checksums are not available.');
      const reply: Review = await (
        await setupRequest('continuous-rim-review', {
          id: recording.id,
          mode: recording.mode,
          indexes: entries.map(({ index }) => index),
          frame_sha256: entries.map(({ sha256 }) => sha256),
          independent_roi_xyxy: [numbers(fields.get('left'), 4), numbers(fields.get('right'), 4)],
          thresholds: numbers(fields.get('levels'), 3),
          radius_range_px: numbers(fields.get('radii'), 2),
          clip_level: numbers(fields.get('clip'), 1)[0],
        })
      ).json();
      if (
        reply.recording_id !== recording.id ||
        reply.physically_validated !== false ||
        reply.endpoints.length !== 2 ||
        reply.endpoints.some((row, index) => row.index !== entries[index].index || row.sha256 !== entries[index].sha256)
      ) {
        throw new Error('Rim review does not match the selected saved frames.');
      }
      setResult(reply);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Saved rim review unavailable.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details aria-label="Diagnostic optical rim review">
      <summary>Inspect optical rim candidates</summary>
      <p>
        Review a saved adjacent pair. Set each box using the original replay image and a radius interval from an
        independent setup reference, not a thresholded highlight. These are raster candidates only, not verified ball
        edges, contact times or physical Face Impact.
      </p>
      <form onSubmit={(event) => void inspect(event)} onChange={() => setResult(null)}>
        <fieldset className="impact-controls__fields" disabled={busy || recording.frames.length < 2}>
          <label>
            First saved frame <input name="first" type="number" min="0" max={recording.frames.length - 2} required />
          </label>
          <label>
            First frame box X0, Y0, X1, Y1 <input name="left" required />
          </label>
          <label>
            Next frame box X0, Y0, X1, Y1 <input name="right" required />
          </label>
          <label>
            Three ascending luma levels <input name="levels" required />
          </label>
          <label>
            Independent minimum and maximum radius (px) <input name="radii" required />
          </label>
          <label>
            Clipping code for the saved raster <input name="clip" type="number" min="1" max="255" required />
          </label>
          <button type="submit">{busy ? 'Inspecting saved pair' : 'Inspect saved pair'}</button>
        </fieldset>
      </form>
      {error && <p role="alert">{error}</p>}
      {result && (
        <>
          <p role="status">
            {result.status === 'pair_candidates_only'
              ? 'Two review-only candidates. Optical ball identity is not confirmed.'
              : 'Pair withheld. Inspect the reason for each saved frame.'}
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem' }}>
            {result.endpoints.map((row) => {
              const [x0, y0, x1, y1] = row.roi_xyxy;
              return (
                <figure key={row.index} style={{ margin: 0, flex: '0 1 20rem', maxWidth: '100%' }}>
                  <svg
                    viewBox={`0 0 ${width} ${height}`}
                    width="320"
                    style={{ maxWidth: '100%' }}
                    role="img"
                    aria-label={`Original frame ${row.index} with diagnostic rim overlay`}
                  >
                    <image href={`data:image/png;base64,${row.original_png_base64}`} width={width} height={height} />
                    <rect x={x0} y={y0} width={x1 - x0} height={y1 - y0} fill="none" stroke="#54acf8" />
                    {row.samples_xy_px.map(([x, y]) => (
                      <circle key={`${x},${y}`} cx={x} cy={y} r="1.5" fill="#e6cf42" />
                    ))}
                  </svg>
                  <figcaption>
                    Frame {row.index} · SHA-256 {row.sha256.slice(0, 12)} ·{' '}
                    {row.reason ?? `${row.samples_xy_px.length} candidate raster samples`}
                  </figcaption>
                </figure>
              );
            })}
          </div>
        </>
      )}
    </details>
  );
}
