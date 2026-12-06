import { renderToStaticMarkup } from 'react-dom/server';
import { describe, it, expect } from 'vitest';
import { LiveImpactStage } from './LiveImpactStage';
import type { LiveImpact } from './RealShotLiveImpact';

const latest: LiveImpact = {
  status: 'calibrated_input_estimate',
  physically_validated: false,
  sensor_contact_time_known: false,
  outline_xy_mm: [
    [-25, -19],
    [25, -19],
    [25, 19],
    [-25, 19],
  ],
  impact: {
    x_mm: -0.22,
    y_mm: 1.15,
    radial_mm: 1.17,
    x_bounds_mm: [-0.24, -0.21],
    y_bounds_mm: [1.12, 1.18],
    radial_bounds_mm: [1.13, 1.2],
  },
};

function render(result?: LiveImpact, reviewEstimates = true) {
  return renderToStaticMarkup(
    <LiveImpactStage
      clubLabel="Synthetic iron"
      latest={result}
      view="latest"
      reviewEstimates={reviewEstimates}
      setView={() => {}}
      shotCount={1}
      hasSavedShot
    />
  );
}

describe('Live Training sensitivity', () => {
  it('shows signed outward-rounded model bounds without claiming physical uncertainty', () => {
    const html = render(latest);
    expect(html).toContain('X -0.3 to -0.2 mm · Y +1.1 to +1.2 mm · From center 1.1 to 1.2 mm');
    expect(html).toContain('Not a physical uncertainty bound.');
  });

  it('keeps conditional results, physical values, and classifications off the default dashboard', () => {
    const html = render(latest, false);
    expect(html).toContain('No physically validated impact point.');
    expect(html).toContain('aria-label="Swing Path"');
    expect(html).toContain('aria-label="Ground Contact"');
    expect(html).toContain('aria-label="Session Heatmap"');
    expect(html.match(/Inconclusive/g)).toHaveLength(2);
    expect(html).not.toContain('live-latest-spot');
    expect(html).not.toContain('Model sensitivity range');
  });

  it('does not make up a radial interval or reuse values from the previous shot', () => {
    const missingRange = { ...latest, impact: { ...latest.impact, radial_bounds_mm: undefined } };
    expect(render(missingRange)).not.toContain('From center 1.1 to');
    const unknown = render();
    expect(unknown).toContain('Shot saved without a supported impact point.');
    expect(unknown).not.toContain('Model sensitivity range');
    expect(unknown).not.toContain('live-latest-spot');
  });
});
