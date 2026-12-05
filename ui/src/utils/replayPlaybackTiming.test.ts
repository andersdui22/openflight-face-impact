import { describe, expect, it } from 'vitest';
import { replayPlaybackStep } from './replayPlaybackTiming';

const frame = (
  index: number,
  arrival: number | null,
  ticks: number | null,
  frequency = 1_000_000,
  sequence = index
) => ({
  index,
  host_timestamp_ns: arrival,
  driver_sample: { native_callback_qpc_ticks: ticks, qpc_frequency_hz: frequency, delivery_sequence: sequence },
});

describe('recorded Replay timing', () => {
  it('uses the callback clock before the independently reported host clock', () => {
    expect(replayPlaybackStep(frame(4, 1, 2000), frame(5, 1, 6000), 'recorded')).toEqual({
      source: 'callback',
      delayMs: 4,
    });
  });

  it('falls back to a measured host interval for grouped or incompatible callback times', () => {
    const first = frame(4, 1, 2000);
    for (const second of [frame(5, 6_000_001, 2000), frame(5, 6_000_001, 3000, 40_000)]) {
      expect(replayPlaybackStep(first, second, 'recorded')).toEqual({ source: 'arrival', delayMs: 6 });
    }
  });

  it('does not convert identical or decreasing delivery times into a recording interval', () => {
    expect(replayPlaybackStep(frame(4, 5, 2), frame(5, 5, 2), 'recorded')).toEqual({
      source: 'unavailable',
      delayMs: null,
    });
    expect(replayPlaybackStep(frame(4, 5, 2), frame(5, 4, 1), 'recorded').source).toBe('unavailable');
  });

  it('does not treat a marked discontinuity or known delivery gap as a continuous clip', () => {
    const first = frame(4, 1000, 2);
    const valid = frame(5, 1100, 3);
    expect(replayPlaybackStep(first, frame(5, 1100, 3, 1_000_000, 6), 'recorded').source).toBe('gap');
    expect(replayPlaybackStep(first, frame(6, 1100, 3, 1_000_000, 5), 'recorded').source).toBe('gap');
    const interrupted = { ...valid, driver_sample: { ...valid.driver_sample, discontinuity: true } };
    expect(replayPlaybackStep(first, interrupted, 'recorded').source).toBe('gap');
    expect(replayPlaybackStep(first, interrupted, 'fixed')).toEqual({ source: 'fixed', delayMs: 125 });
  });

  it('fixed inspection never depends on either clock and ends on the last original frame', () => {
    const first = frame(4, null, null);
    const second = frame(5, null, null);
    expect(replayPlaybackStep(first, second, 'fixed')).toEqual({ source: 'fixed', delayMs: 125 });
    expect(replayPlaybackStep(second, undefined, 'fixed')).toEqual({ source: 'end', delayMs: null });
  });
});
