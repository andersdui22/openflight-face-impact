import type { CameraPreviewView, View } from '../utils/cameraPreviewView';

export function CameraPreviewViewControls({
  value,
  onChange,
}: {
  value: CameraPreviewView;
  onChange: (value: CameraPreviewView) => void;
}) {
  const { view } = value;
  return (
    <div>
      <label>
        Frame view
        <select value={view} onChange={(event) => onChange({ ...value, view: event.target.value as View })}>
          <option value="raw">Original camera image</option>
          <option value="marker">Marker mask</option>
          <option value="ball">Ball edge mask</option>
          <option value="tracking">Tracking overlay (candidates)</option>
          <option value="calibration">Calibration overlay (candidate face edges)</option>
        </select>
      </label>
      {(view === 'marker' || view === 'tracking') && (
        <label>
          Marker luminance {value.markerLevel}
          <input
            type="range"
            min="1"
            max="254"
            value={value.markerLevel}
            onChange={(event) => onChange({ ...value, markerLevel: Number(event.target.value) })}
          />
        </label>
      )}
      {(view === 'ball' || view === 'tracking') && (
        <label>
          Ball edge threshold {value.ballEdge}
          <input
            type="range"
            min="10"
            max="200"
            value={value.ballEdge}
            onChange={(event) => onChange({ ...value, ballEdge: Number(event.target.value) })}
          />
        </label>
      )}
      {view === 'calibration' && (
        <label>
          Face edge threshold {value.faceEdge}
          <input
            type="range"
            min="10"
            max="200"
            value={value.faceEdge}
            onChange={(event) => onChange({ ...value, faceEdge: Number(event.target.value) })}
          />
        </label>
      )}
      {view !== 'raw' && <small>Preview only · raw recordings and tracking decisions are unchanged</small>}
    </div>
  );
}
