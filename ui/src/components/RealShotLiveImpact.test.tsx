import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { RealShotLiveImpact, type LiveImpact } from './RealShotLiveImpact';

const result: LiveImpact = {
  status: 'calibrated_input_estimate',
  physically_validated: false,
  sensor_contact_time_known: false,
  outline_xy_mm: [
    [-25, -14],
    [25, -14],
    [25, 14],
    [-25, 14],
  ],
  impact: {
    x_mm: -3,
    y_mm: 4,
    radial_mm: 5,
    x_bounds_mm: [-3.4, -2.6],
    y_bounds_mm: [3.8, 4.2],
  },
};

describe('Live metric visual rendering', () => {
  it('uses the calibrated numbers and directions, not an illustration scale', () => {
    const html = renderToStaticMarkup(<RealShotLiveImpact result={result} enhanced />);
    expect(html).toContain('Toward heel');
    expect(html).toContain('Above center');
    expect(html).toContain('3.0 mm');
    expect(html).toContain('4.0 mm');
    expect(html).toContain('5.0 mm');
    expect(html).toContain('not physically validated');
  });
  it('names the other directions for opposite signed offsets', () => {
    const opposite = { ...result, impact: { ...result.impact, x_mm: 3, y_mm: -4 } };
    const html = renderToStaticMarkup(<RealShotLiveImpact result={opposite} enhanced />);
    expect(html).toContain('Toward toe');
    expect(html).toContain('Below center');
  });
  it('does not turn unsupported data into a numeric display', () => {
    const invalid = { ...result, impact: { ...result.impact, radial_mm: Number.NaN } };
    expect(renderToStaticMarkup(<RealShotLiveImpact result={invalid} enhanced />)).toBe('');
    expect(renderToStaticMarkup(<RealShotLiveImpact result={{ ...result, status: 'withheld' }} enhanced />)).toBe('');
  });
});

describe('Archived original endpoint fit diagnostics', () => {
  const row = {
    frame_index: 41,
    strong_observed_dots: 5,
    pose_method: 'nonplanar_ap3p_lm',
    pose_rms_px: 0.23,
    optical_rim_samples: 24,
    optical_rim_threshold_shift_px: 0.4,
    sphere_max_residual_rad: 0.0012,
  };
  const reviewed: LiveImpact = {
    ...result,
    departure_bracket_indexes: [41, 42],
    fit_diagnostics: {
      schema: 'openflight-live-face-fit-diagnostics-v1',
      endpoints: [row, { ...row, frame_index: 42, strong_observed_dots: 4 }],
    },
  };
  it('displays actual fit quantities as diagnostics, not impact accuracy', () => {
    const html = renderToStaticMarkup(<RealShotLiveImpact result={reviewed} />);
    expect(html).toContain('Inspect Face Impact fit checks');
    expect(html).toContain('5 observed dots');
    expect(html).toContain('4 observed dots');
    expect(html).toContain('0.23 px fit residual');
    expect(html).toContain('1.20 mrad');
    expect(html).toContain('not impact accuracy or physical validation');
  });
  it('keeps the normal Live layout unchanged and ignores diagnostics of a different window', () => {
    expect(renderToStaticMarkup(<RealShotLiveImpact result={reviewed} enhanced />)).not.toContain(
      'Face Impact fit checks'
    );
    const unrelated = { ...reviewed, departure_bracket_indexes: [45, 46] };
    expect(renderToStaticMarkup(<RealShotLiveImpact result={unrelated} />)).not.toContain('Face Impact fit checks');
  });
  it('distinguishes preceding radius support from the two required endpoint contours', () => {
    const fit = reviewed.fit_diagnostics as Record<string, unknown>;
    const supported = { ...reviewed, fit_diagnostics: { ...fit, address_rim_support_frame_indexes: [37, 38] } };
    const html = renderToStaticMarkup(<RealShotLiveImpact result={supported} />);
    expect(html).toContain('Address frames 37–38 supported the radius search');
    expect(html).toContain('did not replace the two contact');
    const sameEndpoint = { ...reviewed, fit_diagnostics: { ...fit, address_rim_support_frame_indexes: [40, 41] } };
    expect(renderToStaticMarkup(<RealShotLiveImpact result={sameEndpoint} />)).not.toContain(
      'supported the radius search'
    );
  });
});
