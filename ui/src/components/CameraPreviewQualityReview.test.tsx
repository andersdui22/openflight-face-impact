import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { defaultCameraPreviewView } from '../utils/cameraPreviewView';
import { CameraPreviewQualityReview } from './CameraPreviewQualityReview';
import { CameraPreviewFilterProfiles } from './CameraPreviewFilterProfiles';

describe('opt-in camera image review and separate display profiles', () => {
  it('does not present a suggestion before requesting evidence', () => {
    const html = renderToString(
      <CameraPreviewQualityReview origin="" value={defaultCameraPreviewView} onChange={() => {}} />
    );
    expect(html).toContain('Review current image quality');
    expect(html).not.toContain('Try marker level');
  });

  it('initially has only the default preview profile and explicitly excludes hardware', () => {
    const html = renderToString(<CameraPreviewFilterProfiles value={defaultCameraPreviewView} onChange={() => {}} />);
    expect(html).toContain('Default preview filters');
    expect(html).toContain('Separate from camera profiles');
    expect(html).toContain('Does not change the driver, exported images or tracking');
  });
});
