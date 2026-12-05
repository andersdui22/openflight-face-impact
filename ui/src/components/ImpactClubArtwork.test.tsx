import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { ImpactClubArtwork } from './ImpactClubArtwork';

describe('decorative club artwork', () => {
  it.each([
    ['Driver', 'driver'],
    ['5-wood', 'fairway-wood'],
    ['fairway-wood', 'fairway-wood'],
    ['3H', 'hybrid'],
    ['7-jern', 'iron'],
    ['Sand Wedge', 'wedge'],
    ['PW', 'wedge'],
  ])('selects a generic silhouette for %s', (label, family) => {
    expect(renderToStaticMarkup(<ImpactClubArtwork family={label} />)).toContain(
      'data-club-art-family="' + family + '"'
    );
  });

  it('renders only static decoration; left-handed presentation flips the raster', () => {
    const html = renderToStaticMarkup(<ImpactClubArtwork family="wedge" handedness="left" />);
    expect(html).toContain('aria-hidden="true"');
    expect(html).toContain('alt=""');
    expect(html).toContain('data-club-art-family="wedge"');
    expect(html).toContain('scaleX(-1)');
    expect(html).not.toContain('canvas');
  });
});
