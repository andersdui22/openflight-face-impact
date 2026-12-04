import { useState } from 'react';

export type ClubMarkerProfile = {
  club: string;
  reference_px: [number, number][];
  camera_identity: string;
  calibration_json?: string;
  mode: Record<string, unknown> & { width: number; height: number };
};

const key = 'openflight.face-impact.club-marker-profiles.v1';

function storedProfiles(): ClubMarkerProfile[] {
  try {
    const data: unknown = JSON.parse(localStorage.getItem(key) ?? '[]');
    return Array.isArray(data) ? data : [];
  } catch {
    return [];
  }
}

export function RealShotClubProfiles({
  cameraIdentity,
  mode,
  onChange,
}: {
  cameraIdentity: string;
  mode: ClubMarkerProfile['mode'];
  onChange: (profile: ClubMarkerProfile | null) => void;
}) {
  const [profiles, setProfiles] = useState(storedProfiles);
  const [selected, setSelected] = useState('');
  const [club, setClub] = useState('');
  const [points, setPoints] = useState('');
  const [error, setError] = useState('');
  const [calibration, setCalibration] = useState<string>();
  const sameMode = (a: ClubMarkerProfile['mode'], b: ClubMarkerProfile['mode']) =>
    Object.keys(a).length === Object.keys(b).length && Object.keys(a).every((k) => a[k] === b[k]);
  const available = profiles.filter((p) => p?.camera_identity === cameraIdentity && p.mode && sameMode(p.mode, mode));

  function save() {
    try {
      const pairs = points
        .trim()
        .split(/\n+/)
        .map((line) => line.trim().split(/[ ,]+/).map(Number));
      if (
        !club.trim() ||
        club.trim().length > 80 ||
        ![4, 5].includes(pairs.length) ||
        !pairs.every(
          (p) =>
            p.length === 2 &&
            p.every(Number.isFinite) &&
            p[0] >= 0 &&
            p[0] < mode.width &&
            p[1] >= 0 &&
            p[1] < mode.height
        ) ||
        new Set(pairs.map((p) => p.join(','))).size !== pairs.length
      ) {
        throw new Error('Enter a club name and four or five distinct X Y lines inside the image.');
      }
      const result: ClubMarkerProfile = {
        club: club.trim(),
        reference_px: pairs as ClubMarkerProfile['reference_px'],
        camera_identity: cameraIdentity,
        mode,
        calibration_json: calibration,
      };
      const next = [...profiles.filter((p) => p?.club !== result.club || !available.includes(p)), result];
      localStorage.setItem(key, JSON.stringify(next));
      setProfiles(next);
      setSelected(result.club);
      onChange(result);
      setError('');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not save this club profile');
    }
  }

  return (
    <details aria-label="Club marker profiles">
      <summary>Club marker profiles · four or five dots</summary>
      <p>
        Use one head-on reference frame per club with all dots visible. Enter X Y pixels in fixed order; put the upper
        center dot fifth. Replay does not require every dot to be visible.
      </p>
      <label>
        Profile for this recording
        <select
          value={selected}
          onChange={(event) => {
            const value = event.target.value;
            const profile = available.find((p) => p.club === value) ?? null;
            setSelected(value);
            onChange(profile);
            setCalibration(profile?.calibration_json);
            if (profile) {
              setClub(profile.club);
              setPoints(profile.reference_px.map((p) => p.join(' ')).join('\n'));
            }
          }}
        >
          <option value="">Automatic four-dot tracking</option>
          {available.map((p) => (
            <option key={p.club} value={p.club}>
              {p.club} · {p.reference_px.length} dots
            </option>
          ))}
        </select>
      </label>
      <label>
        Club name <input maxLength={80} value={club} onChange={(event) => setClub(event.target.value)} />
      </label>
      <label>
        Reference pixels, one X Y pair per line{' '}
        <textarea value={points} onChange={(event) => setPoints(event.target.value)} />
      </label>
      <label>
        Camera and measured club geometry candidate (optional JSON)
        <input
          type="file"
          accept=".json,application/json"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (!file) return;
            void (async () => {
              try {
                if (file.size > 64 * 1024) throw new Error('Choose a candidate file up to 64 KiB.');
                const raw = await file.text();
                const data = JSON.parse(raw);
                if (
                  data.schema !== 'openflight-real-shot-calibration-candidate-v1' ||
                  data.camera_identity !== cameraIdentity ||
                  !data.mode ||
                  !sameMode(data.mode, mode)
                ) {
                  throw new Error('Use a calibration candidate for the same camera and native mode.');
                }
                setCalibration(raw);
                setError('');
              } catch (failure) {
                setError(failure instanceof Error ? failure.message : 'Could not load calibration candidate');
              }
            })();
          }}
        />
      </label>
      {calibration && (
        <button onClick={() => setCalibration(undefined)}>Remove attached candidate from profile draft</button>
      )}
      <button onClick={save}>Save and select club profile</button>
      {error && <p role="alert">{error}</p>}
      <p>Image reference only. For a metric face model, use separately measured club geometry.</p>
    </details>
  );
}
