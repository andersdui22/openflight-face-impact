import { useState, type FormEvent } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { OpticalAddressProposal } from '../utils/opticalAddressProposal';

type Point = [number, number];
type Frame = { index: number; sha256?: string };
type Mode = Record<string, unknown> & { width: number; height: number };
type Sector = {
  angle_deg: number;
  median_radius_px: number | null;
  signed_drop_y: number | null;
  observed_frames: number;
  state: string;
};
type Review = {
  schema: 'openflight-recorded-optical-edge-review-v1';
  recording_id: string;
  frame_indexes: number[];
  frame_sha256: string[];
  status: 'diagnostic_only';
  frame_count: number;
  radius_band_px: Point;
  angular_span_deg: number;
  max_unknown_gap_deg: number;
  core_clipped_fraction: number;
  edge_clipped_fraction: number;
  sectors: Sector[];
  physically_validated: false;
  sensor_contact_time_known: false;
};

const finite = (value: unknown) => typeof value === 'number' && Number.isFinite(value);
const numberField = (form: FormData, key: string) => {
  const value = String(form.get(key) ?? '').trim();
  return value ? Number(value) : NaN;
};

function reviewRange(value: number, lower: number, upper: number) {
  return finite(value) && value >= lower && value <= upper;
}

function isReview(result: Review, id: string, frames: Frame[]) {
  return (
    result.schema === 'openflight-recorded-optical-edge-review-v1' &&
    result.recording_id === id &&
    result.status === 'diagnostic_only' &&
    result.physically_validated === false &&
    result.sensor_contact_time_known === false &&
    result.frame_count === frames.length &&
    JSON.stringify(result.frame_indexes) === JSON.stringify(frames.map(({ index }) => index)) &&
    JSON.stringify(result.frame_sha256) === JSON.stringify(frames.map(({ sha256 }) => sha256)) &&
    Array.isArray(result.radius_band_px) &&
    result.radius_band_px.length === 2 &&
    result.radius_band_px.every(finite) &&
    [
      result.angular_span_deg,
      result.max_unknown_gap_deg,
      result.core_clipped_fraction,
      result.edge_clipped_fraction,
    ].every(finite) &&
    Array.isArray(result.sectors) &&
    result.sectors.length === 24 &&
    result.sectors.every(
      (sector, index) =>
        sector.angle_deg === index * 15 &&
        Number.isSafeInteger(sector.observed_frames) &&
        sector.observed_frames >= 0 &&
        sector.observed_frames <= frames.length &&
        typeof sector.state === 'string' &&
        (sector.median_radius_px === null || finite(sector.median_radius_px)) &&
        (sector.signed_drop_y === null || finite(sector.signed_drop_y))
    ) &&
    reviewRange(result.angular_span_deg, 0, 360) &&
    reviewRange(result.max_unknown_gap_deg, 0, 360) &&
    reviewRange(result.core_clipped_fraction, 0, 1) &&
    reviewRange(result.edge_clipped_fraction, 0, 1)
  );
}

function SectorRing({ sectors }: { sectors: Sector[] }) {
  return (
    <svg viewBox="0 0 220 132" width="220" role="img" aria-label="Optical edge support by image direction">
      <circle cx="110" cy="65" r="44" fill="none" stroke="#9aacaf" />
      {sectors.map((sector) => {
        const a = (sector.angle_deg * Math.PI) / 180;
        const color =
          sector.state === 'supported'
            ? '#006d58'
            : ['unevaluable', 'unknown_dark_gap'].includes(sector.state) || !sector.observed_frames
              ? '#87969b'
              : '#9a651a';
        return (
          <circle key={sector.angle_deg} cx={110 + Math.cos(a) * 44} cy={65 + Math.sin(a) * 44} r="4.3" fill={color}>
            <title>
              {sector.angle_deg}° · {sector.state}
            </title>
          </circle>
        );
      })}
      <text x="169" y="69" fill="currentColor" fontSize="11">
        0° right
      </text>
      <text x="110" y="126" textAnchor="middle" fill="currentColor" fontSize="11">
        90° down
      </text>
    </svg>
  );
}

export function RealShotOpticalEdgeSupportReview({
  recording,
  proposal,
}: {
  recording: { id: string; mode: Mode; frames: Frame[] };
  proposal?: OpticalAddressProposal;
}) {
  const [review, setReview] = useState<Review | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [applied, setApplied] = useState<{ value: OpticalAddressProposal; revision: number }>();

  async function inspect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setReview(null);
    setError('');
    setBusy(true);
    try {
      const first = numberField(form, 'first');
      const count = numberField(form, 'count');
      const x = numberField(form, 'x');
      const y = numberField(form, 'y');
      const radius = numberField(form, 'radius');
      if (
        !Number.isInteger(first) ||
        first < 0 ||
        !Number.isInteger(count) ||
        count < 1 ||
        count > 8 ||
        first + count > recording.frames.length ||
        ![x, y, radius].every(finite)
      )
        throw new Error('Choose a valid address window and pixel proposal.');
      const frames = recording.frames.slice(first, first + count);
      if (frames.some((frame, offset) => frame.index !== first + offset || !frame.sha256)) {
        throw new Error('The saved original frame identities do not match this window.');
      }
      const result = (await (
        await setupRequest('continuous-optical-edge-review', {
          id: recording.id,
          mode: recording.mode,
          first_index: first,
          frame_sha256: frames.map(({ sha256 }) => sha256),
          center_xy_px: [x, y],
          radius_px: radius,
          stationary_confirmed: form.has('stationary'),
        })
      ).json()) as Review;
      if (!isReview(result, recording.id, frames))
        throw new Error('The review did not identify this original address window.');
      setReview(result);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Original luma review unavailable.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details aria-label="Stationary optical edge diagnostics">
      <summary>Review edge visibility at address</summary>
      <p>
        Compare the original brightness around a stationary ball proposal. Use a center and radius in native pixels from
        setup or your review of the original image, not the zoomed preview. Darkness or a highlight alone does not
        establish a ball edge or an occlusion.
      </p>
      {proposal && (
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setApplied({ value: proposal, revision: (applied?.revision ?? 0) + 1 });
            setReview(null);
            setError('');
          }}
        >
          Use tracked address proposal (frames {proposal.first}–{proposal.first + proposal.count - 1})
        </button>
      )}
      <form
        key={applied?.revision}
        onSubmit={(event) => void inspect(event)}
        onChange={() => {
          setReview(null);
          setError('');
        }}
      >
        <fieldset className="impact-controls__fields" disabled={busy || !recording.frames.length}>
          <label>
            First address frame{' '}
            <input
              name="first"
              type="number"
              min="0"
              max={recording.frames.length - 1}
              defaultValue={applied?.value.first}
              required
            />
          </label>
          <label>
            Consecutive frames{' '}
            <input name="count" type="number" min="1" max="8" defaultValue={applied?.value.count ?? 3} required />
          </label>
          <label>
            Center X (px) <input name="x" type="number" step="any" defaultValue={applied?.value.x} required />
          </label>
          <label>
            Center Y (px) <input name="y" type="number" step="any" defaultValue={applied?.value.y} required />
          </label>
          <label>
            Proposal radius (px){' '}
            <input
              name="radius"
              type="number"
              step="any"
              min="8"
              max="128"
              defaultValue={applied?.value.radius}
              required
            />
          </label>
          <label>
            <input name="stationary" type="checkbox" required /> The ball is stationary across these frames
          </label>
          <button type="submit">{busy ? 'Reviewing original frames…' : 'Review optical edge support'}</button>
        </fieldset>
      </form>
      {error && <p role="alert">{error}</p>}
      {review && (
        <div>
          <p role="status">
            {review.frame_count} distinct original luma frames. Diagnostic only; no verified rim or depth.
          </p>
          <dl>
            <dt>Evaluated radius band</dt>
            <dd>
              {review.radius_band_px[0].toFixed(1)}–{review.radius_band_px[1].toFixed(1)} px around the proposal
            </dd>
            <dt>Directional support</dt>
            <dd>
              {review.sectors.filter((sector) => sector.state === 'supported').length} of 24 sectors supported ·{' '}
              {review.angular_span_deg}° covering arc · largest unexplained dark gap {review.max_unknown_gap_deg}°
            </dd>
            <dt>Near-clip luma</dt>
            <dd>
              Core {(review.core_clipped_fraction * 100).toFixed(1)}% · edge band{' '}
              {(review.edge_clipped_fraction * 100).toFixed(1)}%
            </dd>
          </dl>
          <SectorRing sectors={review.sectors} />
          <small>
            Green: consistent outward drop. Amber: uncertain or conflicting change. Grey: dark or unevaluable.
          </small>
        </div>
      )}
    </details>
  );
}
