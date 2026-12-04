import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { CameraPreviewViewControls } from './CameraPreviewViewControls';
import { cameraPreviewViewQuery, defaultCameraPreviewView } from '../utils/cameraPreviewView';

describe('CameraPreviewViewControls', () => {
  it('does not alter the original camera URL and sends only relevant settings for diagnostic views', () => {
    expect(cameraPreviewViewQuery(defaultCameraPreviewView)).toBe('');
    expect(cameraPreviewViewQuery({ ...defaultCameraPreviewView, view: 'tracking' })).toBe(
      '&view=tracking&marker_level=200&ball_edge=60'
    );
    expect(cameraPreviewViewQuery({ ...defaultCameraPreviewView, view: 'calibration', faceEdge: 100 })).toBe(
      '&view=calibration&face_edge=100'
    );
  });

  it('does not imply candidate face edges are calibrated', () => {
    const html = renderToString(
      <CameraPreviewViewControls value={{ ...defaultCameraPreviewView, view: 'calibration' }} onChange={() => {}} />
    );
    expect(html).toContain('candidate face edges');
    expect(html).toContain('raw recordings and tracking decisions are unchanged');
    expect(html).not.toContain('Ball edge threshold');
  });
});
