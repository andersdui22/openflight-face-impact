import { useState } from 'react';
import {
  defaultLiveDetection,
  liveDetectionFields,
  liveDetectionKey,
  validLiveDetection,
  type LiveDetectionSettings,
} from '../utils/liveDetectionSettings';

export function LiveDetectionSettingsForm({
  settings,
  onChange,
}: {
  settings: LiveDetectionSettings;
  onChange: (value: LiveDetectionSettings) => void;
}) {
  const [notice, setNotice] = useState('');
  function save(value: LiveDetectionSettings) {
    onChange(value);
    try {
      localStorage.setItem(liveDetectionKey, JSON.stringify(value));
      setNotice('Saved for the next automatic recording start.');
    } catch {
      setNotice('Applied for this session only. Your preferences could not be saved.');
    }
  }

  return (
    <details className="impact-controls">
      <summary>Advanced live detection</summary>
      <p>
        These values apply the next time automatic shots start. They do not change a running session, the camera image,
        saved raw frames or Replay filters.
      </p>
      <form
        aria-label="Live detection settings"
        className="impact-controls__fields"
        key={JSON.stringify(settings)}
        onSubmit={(event) => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          const raw = {
            threshold: Number(fields.get('threshold')),
            minimum_area: Number(fields.get('minimum_area')),
            marker_threshold: Number(fields.get('marker_threshold')),
          };
          if (validLiveDetection(raw)) save(raw);
        }}
      >
        {liveDetectionFields.map(({ key, label, min, max }) => (
          <label key={key}>
            {label}
            <input type="number" name={key} min={min} max={max} step={1} required defaultValue={settings[key]} />
          </label>
        ))}
        <button type="submit">Save live detection settings</button>
        <button type="button" onClick={() => save({ ...defaultLiveDetection })}>
          Restore live detection defaults
        </button>
      </form>
      {notice && <p role="status">{notice}</p>}
    </details>
  );
}
