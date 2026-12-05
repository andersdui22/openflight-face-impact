import { useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

type Delivery = {
  rate_per_second: number;
  median_interval_ms: number;
  max_interval_ms: number;
  zero_intervals: number;
};

type NativeIntervals = {
  intervals: number;
  median_interval_ms: number;
  max_interval_ms: number;
  shared_timestamps: number;
  nonzero_under_1_ms: number;
  at_least_10_ms: number;
};

type Summary = {
  schema: 'openflight-recorded-luma-window-v1';
  recording_id: string;
  first: number;
  last: number;
  frames: number;
  unique_payloads: number;
  unique_luma_rasters: number;
  longest_identical_luma_run: [number, number] | null;
  luma_code_0_or_1_fraction: number;
  luma_source: 'original_unscaled_luma' | 'decoded_mjpg_gray';
  host_delivery: Delivery | null;
  native_timing?: { sample_clock: NativeIntervals | null; callback_clock: NativeIntervals | null };
  skipped_delivery_numbers: number | null;
  sensor_timing_verified: false;
};

const HALF_WINDOW = { '9': 4, '17': 8, '41': 20 };

function formatNativeIntervals(clock?: NativeIntervals | null) {
  if (!clock) return 'Unavailable for these frames';
  return (
    `${clock.intervals} intervals · median ${clock.median_interval_ms.toFixed(2)} ms · longest ${clock.max_interval_ms.toFixed(2)} ms` +
    ` · ${clock.shared_timestamps} shared timestamps · ${clock.nonzero_under_1_ms} nonzero under 1 ms · ${clock.at_least_10_ms} at least 10 ms`
  );
}

function matchesWindow(reply: Summary, recordingId: string, first: number, last: number) {
  return (
    reply?.schema === 'openflight-recorded-luma-window-v1' &&
    reply.recording_id === recordingId &&
    reply.sensor_timing_verified === false &&
    reply.first === first &&
    reply.last === last &&
    reply.frames === last - first + 1
  );
}

export function RecordedLumaWindowReview({
  recordingId,
  frameIndex,
  frameCount,
}: {
  recordingId: string;
  frameIndex: number;
  frameCount: number;
}) {
  const [window, setWindow] = useState<keyof typeof HALF_WINDOW>('17');
  const [result, setResult] = useState<Summary>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const first = Math.max(0, frameIndex - HALF_WINDOW[window]);
  const last = Math.min(frameCount - 1, frameIndex + HALF_WINDOW[window]);

  async function review() {
    if (busy || first > last) return;
    setBusy(true);
    setResult(undefined);
    setError('');
    try {
      const response = await setupRequest('continuous-luma-window', { id: recordingId, first, last });
      const reply = (await response.json()) as Summary;
      if (!matchesWindow(reply, recordingId, first, last)) throw new Error('Review did not match the saved frames.');
      setResult(reply);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Original image review unavailable.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details aria-label="Original image and delivery review">
      <summary>Inspect original image signal and delivery</summary>
      <p>
        Compare saved image content around the selected frame. This does not start the camera or change any settings.
      </p>
      <label>
        Maximum frames to inspect
        <select
          value={window}
          disabled={busy}
          onChange={(event) => {
            setWindow(event.target.value as keyof typeof HALF_WINDOW);
            setResult(undefined);
            setError('');
          }}
        >
          <option value="9">9</option>
          <option value="17">17</option>
          <option value="41">41</option>
        </select>
      </label>{' '}
      <button type="button" disabled={busy || first > last} onClick={() => void review()}>
        {busy ? 'Reviewing originals…' : `Review frames ${first}–${last}`}
      </button>
      {error && <p role="alert">{error}</p>}
      {result && (
        <section aria-label="Saved image signal results" aria-live="polite">
          <h4>
            Frames {result.first}–{result.last}
          </h4>
          <dl>
            <div>
              <dt>Distinct saved payloads</dt>
              <dd>
                {result.unique_payloads} of {result.frames}
              </dd>
            </div>
            <div>
              <dt>Distinct luminance images</dt>
              <dd>
                {result.unique_luma_rasters} of {result.frames}
              </dd>
            </div>
            <div>
              <dt>Longest consecutive run of identical luminance</dt>
              <dd>
                {result.longest_identical_luma_run
                  ? `Frames ${result.longest_identical_luma_run.join('–')}`
                  : 'None in this window'}
              </dd>
            </div>
            <div>
              <dt>
                {result.luma_source === 'decoded_mjpg_gray' ? 'Decoded grayscale' : 'Unscaled luma'} pixels at code 0 or
                1
              </dt>
              <dd>{(100 * result.luma_code_0_or_1_fraction).toFixed(2)}%</dd>
            </div>
            <div>
              <dt>Host delivery rate</dt>
              <dd>
                {result.host_delivery
                  ? `${result.host_delivery.rate_per_second.toFixed(1)} arrivals/s · median ${result.host_delivery.median_interval_ms.toFixed(2)} ms · longest ${result.host_delivery.max_interval_ms.toFixed(2)} ms · ${result.host_delivery.zero_intervals} shared timestamps`
                  : 'Unavailable for these frames'}
              </dd>
            </div>
            <div>
              <dt>Media Foundation sample timestamps</dt>
              <dd>{formatNativeIntervals(result.native_timing?.sample_clock)}</dd>
            </div>
            <div>
              <dt>Native callback arrival timestamps</dt>
              <dd>{formatNativeIntervals(result.native_timing?.callback_clock)}</dd>
            </div>
            <div>
              <dt>Skipped driver delivery numbers</dt>
              <dd>{result.skipped_delivery_numbers ?? 'Unavailable for these frames'}</dd>
            </div>
          </dl>
          <p>
            Host delivery, sample timestamps and native callback arrivals are distinct. None verify exposure timing.
          </p>
        </section>
      )}
    </details>
  );
}
