import { describe, expect, it } from 'vitest';
import { liveImpactBlockerExplanations } from './liveImpactBlockers';

describe('saved impact blockers', () => {
  it('distinguishes setup, observed ball evidence and timing with a stable primary reason', () => {
    expect(
      liveImpactBlockerExplanations([
        'no_observed_optical_ball_rim',
        'no_camera_mode_calibration_candidate',
        'no_supported_contact_phase_model',
        'no_camera_mode_calibration_candidate',
      ])
    ).toEqual([
      'No calibration is attached for this camera and mode.',
      'The original images did not verify a usable ball outline.',
      'A supported contact estimate is not available for the departure interval.',
    ]);
  });

  it('does not invent evidence for legacy, malformed or unknown results', () => {
    expect(liveImpactBlockerExplanations(undefined)).toEqual([]);
    expect(liveImpactBlockerExplanations('no_observed_optical_ball_rim')).toEqual([]);
    expect(liveImpactBlockerExplanations(['maybe']).length).toBe(0);
  });
});
