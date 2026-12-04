import { useState } from 'react';
import { defaultCameraPreviewView } from '../utils/cameraPreviewView';
import type { CameraPreviewView } from '../utils/cameraPreviewView';

const storageKey = 'openflight.face-impact.preview-filter-profiles.v1';
type FilterProfile = { name: string; settings: CameraPreviewView };

function loadProfiles(): FilterProfile[] {
  try {
    const data: unknown = JSON.parse(localStorage.getItem(storageKey) ?? '[]');
    if (!Array.isArray(data)) return [];
    return data.filter(
      ({ name, settings } = {}) =>
        typeof name === 'string' &&
        name.trim() === name &&
        name.length > 0 &&
        name.length <= 40 &&
        settings &&
        ['raw', 'marker', 'ball', 'tracking', 'calibration'].includes(settings.view) &&
        Number.isInteger(settings.markerLevel) &&
        settings.markerLevel >= 1 &&
        settings.markerLevel <= 254 &&
        Number.isInteger(settings.ballEdge) &&
        settings.ballEdge >= 10 &&
        settings.ballEdge <= 200 &&
        Number.isInteger(settings.faceEdge) &&
        settings.faceEdge >= 10 &&
        settings.faceEdge <= 200
    );
  } catch {
    return [];
  }
}

export function CameraPreviewFilterProfiles({
  value,
  onChange,
}: {
  value: CameraPreviewView;
  onChange: (value: CameraPreviewView) => void;
}) {
  const [profiles, setProfiles] = useState(loadProfiles);
  const [name, setName] = useState('');
  const [selected, setSelected] = useState('');
  const [status, setStatus] = useState('');
  const cleanName = name.trim();
  const existing = profiles.find((row) => row.name === selected);
  const matchingName = profiles.some((row) => row.name === cleanName);

  function persist(next: FilterProfile[], result: string) {
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
      setProfiles(next);
      setStatus(result);
      return true;
    } catch {
      setStatus('Could not write saved preview filters.');
      return false;
    }
  }

  return (
    <fieldset>
      <legend>Preview filter profiles</legend>
      <label>
        Saved preview filter
        <select
          value={selected}
          onChange={(event) => {
            setSelected(event.target.value);
            setName(event.target.value);
          }}
        >
          <option value="">Default preview filters</option>
          {profiles.map(({ name: label }) => (
            <option key={label} value={label}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        onClick={() => {
          onChange(existing?.settings ?? defaultCameraPreviewView);
          setStatus('Loaded preview settings only.');
        }}
      >
        Load preview filter
      </button>
      <label>
        Preview filter name
        <input value={name} onChange={(event) => setName(event.target.value)} maxLength={40} />
      </label>
      <button
        type="button"
        disabled={!cleanName}
        onClick={() => {
          const updated = [...profiles.filter((row) => row.name !== cleanName), { name: cleanName, settings: value }];
          if (persist(updated, 'Saved preview filter.')) setSelected(cleanName);
        }}
      >
        {matchingName ? 'Update saved preview filter' : 'Save new preview filter'}
      </button>
      <button
        type="button"
        disabled={!existing}
        onClick={() => {
          if (
            persist(
              profiles.filter((row) => row.name !== selected),
              'Deleted preview filter.'
            )
          ) {
            setSelected('');
            setName('');
          }
        }}
      >
        Delete saved preview filter
      </button>
      {status && <small role="status">{status}</small>}
      <small>Separate from camera profiles. Does not change the driver, exported images or tracking.</small>
    </fieldset>
  );
}
