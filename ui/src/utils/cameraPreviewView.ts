export type View = 'raw' | 'marker' | 'ball' | 'tracking' | 'calibration';

export interface CameraPreviewView {
  view: View;
  markerLevel: number;
  ballEdge: number;
  faceEdge: number;
}

export const defaultCameraPreviewView: CameraPreviewView = {
  view: 'raw',
  markerLevel: 200,
  ballEdge: 60,
  faceEdge: 80,
};

export function cameraPreviewViewQuery({ view, markerLevel, ballEdge, faceEdge }: CameraPreviewView): string {
  if (view === 'raw') return '';
  const params = new URLSearchParams({ view });
  if (view === 'marker' || view === 'tracking') params.set('marker_level', String(markerLevel));
  if (view === 'ball' || view === 'tracking') params.set('ball_edge', String(ballEdge));
  if (view === 'calibration') params.set('face_edge', String(faceEdge));
  return `&${params}`;
}
