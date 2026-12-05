import { useState, type FormEvent } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { ClubMarkerProfile } from './RealShotClubProfiles';

type Family = 'iron' | 'wedge' | 'driver' | 'wood';
type Face = {
  surface: 'planar' | 'curved';
  family: Family;
  model_id: string;
  evidence_source: string;
  marker_xy_mm?: number[][];
  marker_xyz_mm?: number[][];
  face_outline_xy_mm: number[][];
  bulge_radius_mm?: number;
  roll_radius_mm?: number;
};

export type LiveMetricSetup = {
  schema: 'openflight-live-metric-setup-v1';
  face_reference: Face;
  marker_ids_in_face_order: string[];
  reference_marker_ids: string[];
  marker_binding_source: string;
  reference_confirmed: true;
  ball_radius_mm: number;
  ball_radius_source: string;
};

function points(raw: string, dimensions: number) {
  return raw
    .trim()
    .split(/[;\n]+/)
    .map((part) => {
      const row = part
        .trim()
        .split(/[,\s]+/)
        .map(Number);
      if (row.length !== dimensions || !row.every(Number.isFinite)) {
        throw new Error('Enter one finite measured point per line.');
      }
      return row;
    });
}

function format(rows?: number[][]) {
  return (Array.isArray(rows) && rows.every(Array.isArray) ? rows : []).map((row) => row.join(', ')).join('\n') ?? '';
}

function candidateGeometry(raw?: string): Partial<Face> {
  try {
    const value = JSON.parse(raw ?? '');
    return value.geometry && typeof value.geometry === 'object' ? value.geometry : {};
  } catch {
    return {};
  }
}

export function RealShotLiveMetricSetup({
  profile,
  disabled,
  onSave,
}: {
  profile: ClubMarkerProfile;
  disabled: boolean;
  onSave: (setup?: LiveMetricSetup) => void;
}) {
  const prior = profile.live_metric_setup;
  const geometry = prior?.face_reference ?? candidateGeometry(profile.calibration_json);
  const [family, setFamily] = useState<Family>(geometry.family ?? (geometry.surface === 'curved' ? 'driver' : 'iron'));
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const curved = family === 'driver' || family === 'wood';
  const markerIds = ['A', 'B', 'C', 'D', 'E'].slice(0, profile.reference_px.length);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const value = (name: string) => String(fields.get(name) ?? '').trim();
    setNotice('');
    setError('');
    setBusy(true);
    try {
      if (!fields.has('confirmed')) throw new Error('Confirm the measured reference identities first.');
      const xyz = points(value('markers'), curved ? 3 : 2);
      const setup: LiveMetricSetup = {
        schema: 'openflight-live-metric-setup-v1',
        face_reference: {
          family,
          surface: curved ? 'curved' : 'planar',
          model_id: value('model'),
          evidence_source: value('faceSource'),
          face_outline_xy_mm: points(value('outline'), 2),
          ...(curved
            ? { marker_xyz_mm: xyz, bulge_radius_mm: Number(value('bulge')), roll_radius_mm: Number(value('roll')) }
            : { marker_xy_mm: xyz }),
        },
        marker_ids_in_face_order: markerIds,
        reference_marker_ids: value('referenceOrder').split(/[\s,]+/),
        marker_binding_source: value('bindingSource'),
        reference_confirmed: true,
        ball_radius_mm: Number(value('radius')),
        ball_radius_source: value('radiusSource'),
      };
      const response = await setupRequest('live-metric-profile-review', { club_profile: profile, setup });
      const result = await response.json();
      if (result.physically_validated !== false || !Number.isFinite(result.reference_fit_rms_px)) {
        throw new Error('This reference did not produce a supported software fit.');
      }
      onSave(setup);
      setNotice(
        `Saved live reference. Image fit ${result.reference_fit_rms_px.toFixed(2)} px; not physical precision.`
      );
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Live measurement setup could not be verified.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details aria-label="Live Face Impact setup">
      <summary>Live Face Impact setup for this club</summary>
      <p>
        Set up once using independently measured club and ball geometry. The app attempts each shot automatically and
        withholds an estimate when the images do not support it.
      </p>
      {!profile.calibration_json ? (
        <p>First attach and save compatible camera optics for this club.</p>
      ) : (
        <form onSubmit={(event) => void save(event)}>
          <fieldset disabled={disabled || busy}>
            <legend>Measured geometry, with origin at face centre</legend>
            <label>
              Live face type{' '}
              <select value={family} onChange={(event) => setFamily(event.target.value as Family)}>
                <option value="iron">Iron · planar</option>
                <option value="wedge">Wedge · planar</option>
                <option value="driver">Driver · curved</option>
                <option value="wood">Wood · curved</option>
              </select>
            </label>
            <p>Use +X toward the toe, +Y toward the crown and, for curved faces, +Z outward from the centre tangent.</p>
            <label>
              Live face model ID <input name="model" defaultValue={geometry.model_id ?? profile.club} required />
            </label>
            <label>
              Live face measurement source <input name="faceSource" defaultValue={geometry.evidence_source} required />
            </label>
            <label>
              Live measured markers A–{markerIds.at(-1)} ({curved ? 'X,Y,Z' : 'X,Y'} mm)
              <textarea
                name="markers"
                key={curved ? 'curved' : 'planar'}
                defaultValue={format(curved ? geometry.marker_xyz_mm : geometry.marker_xy_mm)}
                required
              />
            </label>
            <label>
              Live measured outline (X,Y mm){' '}
              <textarea name="outline" defaultValue={format(geometry.face_outline_xy_mm)} required />
            </label>
            {curved && (
              <>
                <label>
                  Live measured bulge (mm){' '}
                  <input
                    name="bulge"
                    type="number"
                    step="any"
                    min="0.01"
                    defaultValue={geometry.bulge_radius_mm}
                    required
                  />
                </label>
                <label>
                  Live measured roll (mm){' '}
                  <input
                    name="roll"
                    type="number"
                    step="any"
                    min="0.01"
                    defaultValue={geometry.roll_radius_mm}
                    required
                  />
                </label>
              </>
            )}
            <p>Match the measured A–{markerIds.at(-1)} labels to these saved reference positions:</p>
            <ol>
              {profile.reference_px.map(([x, y], i) => (
                <li key={i}>
                  X {x.toFixed(1)}, Y {y.toFixed(1)} px
                </li>
              ))}
            </ol>
            <label>
              Physical labels in saved pixel order{' '}
              <input name="referenceOrder" defaultValue={prior?.reference_marker_ids.join(', ')} required />
            </label>
            <label>
              Live marker identity source{' '}
              <input name="bindingSource" defaultValue={prior?.marker_binding_source} required />
            </label>
            <label>
              Live measured ball radius (mm){' '}
              <input name="radius" type="number" min="0.01" step="any" defaultValue={prior?.ball_radius_mm} required />
            </label>
            <label>
              Live ball radius source <input name="radiusSource" defaultValue={prior?.ball_radius_source} required />
            </label>
            <label>
              <input name="confirmed" type="checkbox" required /> I checked the reference marker identities against the
              measured face.
            </label>
            <button type="submit">Verify and save live setup</button>
            {prior && (
              <button type="button" onClick={() => onSave()}>
                Remove live metric setup
              </button>
            )}
          </fieldset>
        </form>
      )}
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
