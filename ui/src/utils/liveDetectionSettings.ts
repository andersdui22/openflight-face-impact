export type LiveDetectionSettings = {
  threshold: number;
  minimum_area: number;
  marker_threshold: number;
};

export const liveDetectionKey = 'openflight.face-impact.live-detection.v1';
export const defaultLiveDetection: LiveDetectionSettings = { threshold: 220, minimum_area: 200, marker_threshold: 100 };

export const liveDetectionFields = [
  { key: 'threshold', label: 'Live ball luminance threshold', min: 0, max: 254 },
  { key: 'minimum_area', label: 'Live minimum ball area (pixels²)', min: 25, max: 100_000 },
  { key: 'marker_threshold', label: 'Live marker luminance threshold', min: 0, max: 254 },
] as const;

export function validLiveDetection(input: unknown): input is LiveDetectionSettings {
  if (!input || typeof input !== 'object') return false;
  const settings = input as Partial<LiveDetectionSettings>;
  return liveDetectionFields.every(({ key, min, max }) => {
    const value = settings[key];
    return typeof value === 'number' && Number.isInteger(value) && value >= min && value <= max;
  });
}

export function readLiveDetection(): LiveDetectionSettings {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(liveDetectionKey) ?? 'null');
    if (validLiveDetection(raw)) {
      return { threshold: raw.threshold, minimum_area: raw.minimum_area, marker_threshold: raw.marker_threshold };
    }
  } catch {
    // An unavailable or malformed local preference cannot change detector defaults.
  }
  return { ...defaultLiveDetection };
}
