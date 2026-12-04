import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { FaceImpactShotCapture } from './FaceImpactShotCapture';

describe('FaceImpactShotCapture', () => {
  it('shows record and export on the shot surface', () => {
    const html = renderToString(<FaceImpactShotCapture />);
    expect(html).toContain('Record shot');
    expect(html).toContain('Export shot ZIP');
    expect(html).toContain('ELP camera must already be running');
  });
});
