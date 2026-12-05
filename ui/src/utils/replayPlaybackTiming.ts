type DeliveredFrame = {
  index: number;
  host_timestamp_ns?: number | null;
  driver_sample: {
    discontinuity?: boolean;
    delivery_sequence?: number | null;
    native_callback_qpc_ticks?: number | null;
    qpc_frequency_hz?: number | null;
  } | null;
};

export type ReplayPacing = 'recorded' | 'fixed';

type Step =
  | { delayMs: number; source: 'callback' | 'arrival' | 'fixed' }
  | { delayMs: null; source: 'end' | 'gap' | 'unavailable' };

// Display only. Neither delivery clocks nor this operator-controlled interval
// supply sensor exposure times, interpolated frames, or analysis timestamps.
const FRAME_INSPECTION_INTERVAL_MS = 125;

function delta(left?: number | null, right?: number | null) {
  return left != null && right != null && Number.isFinite(left) && Number.isFinite(right) && right > left
    ? right - left
    : null;
}

export function replayPlaybackStep(
  current: DeliveredFrame | undefined,
  next: DeliveredFrame | undefined,
  pacing: ReplayPacing
): Step {
  if (!current || !next) return { delayMs: null, source: 'end' };
  if (pacing === 'fixed') return { delayMs: FRAME_INSPECTION_INTERVAL_MS, source: 'fixed' };
  const first = current.driver_sample;
  const second = next.driver_sample;
  if (
    next.index !== current.index + 1 ||
    second?.discontinuity ||
    (first?.delivery_sequence != null &&
      second?.delivery_sequence != null &&
      second.delivery_sequence !== first.delivery_sequence + 1)
  )
    return { delayMs: null, source: 'gap' };
  const ticks = delta(first?.native_callback_qpc_ticks, second?.native_callback_qpc_ticks);
  const frequency = first?.qpc_frequency_hz;
  if (ticks !== null && frequency && frequency > 0 && frequency === second?.qpc_frequency_hz) {
    const delayMs = (ticks * 1000) / frequency;
    if (Number.isFinite(delayMs) && delayMs > 0) return { delayMs, source: 'callback' };
  }
  const arrival = delta(current.host_timestamp_ns, next.host_timestamp_ns);
  if (arrival !== null && Number.isFinite(arrival)) return { delayMs: arrival / 1e6, source: 'arrival' };
  return { delayMs: null, source: 'unavailable' };
}
