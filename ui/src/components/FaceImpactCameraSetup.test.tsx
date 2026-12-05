import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { FaceImpactCameraSetup } from './FaceImpactCameraSetup';

describe('Face Impact camera tools by desktop page', () => {
  it('keeps camera connection controls on the camera page and hides diagnostic/export tools', () => {
    const html = renderToStaticMarkup(<FaceImpactCameraSetup diagnostics={null} page="camera" />);
    expect(html).toContain('<button>Scan Windows cameras</button>');
    expect(html).toContain('<button>Start or reconnect fixture</button>');
    expect(html).toMatch(/<button[^>]*hidden=""[^>]*>Record and export diagnostic<\/button>/);
    expect(html).toMatch(/<label[^>]*hidden=""[^>]*>Exposure \(driver units\)/);
    expect(html).not.toContain('Camera setup and diagnostics</summary>');
  });

  it('retains the combined form in the legacy layout', () => {
    const html = renderToStaticMarkup(<FaceImpactCameraSetup diagnostics={null} />);
    expect(html).toContain('Camera setup and diagnostics</summary>');
    expect(html).toContain('<label>Exposure (driver units)');
    expect(html).not.toContain('hidden=""');
  });

  it('separates vision and diagnostics without removing connection state', () => {
    const vision = renderToStaticMarkup(<FaceImpactCameraSetup diagnostics={null} page="vision" />);
    expect(vision).toContain('<label>Exposure (driver units)');
    expect(vision).toMatch(/<button[^>]*hidden=""[^>]*>Start or reconnect fixture<\/button>/);
    const diagnostics = renderToStaticMarkup(<FaceImpactCameraSetup diagnostics={null} page="diagnostics" />);
    expect(diagnostics).toContain('<dt>Capture backend / identity status</dt>');
    expect(diagnostics).toMatch(/<button disabled="">Record and export diagnostic<\/button>/);
  });
});
