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
