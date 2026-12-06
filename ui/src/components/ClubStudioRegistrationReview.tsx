import { useState, type FormEvent, type ReactNode } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { MeshScaleInput } from '../services/clubStudioMesh';
import { isRegistrationReview, type RegistrationReview } from '../utils/realShotNamedClubStore';
import { ClubStudioCandidateSave } from './ClubStudioCandidateSave';
import type { MeshPick, MeshPoint } from './clubStudioPreview';

type Group = '' | 'fit' | 'held_out';
type PointForm = { group: Group; axes: [string, string, string] };
type Pair = { landmark_id: string; source_xyz: MeshPoint; face_xyz_mm: MeshPoint };
type Outcome = { key: string; result?: RegistrationReview; error?: string };
type Props = {
  sourceSha256: string;
  labels: readonly string[];
  points: Readonly<Partial<Record<string, MeshPick>>>;
  scale: MeshScaleInput | null;
  renderSoleReview?: (input: object, measurementFrame: string) => ReactNode;
};

const DEFAULT_POINT: PointForm = { group: '', axes: ['', '', ''] };

function toPoint(axes: PointForm['axes']): MeshPoint | null {
  if (axes.some((axis) => axis.trim() === '')) return null;
  const point: MeshPoint = [Number(axes[0]), Number(axes[1]), Number(axes[2])];
  return point.every((axis) => Number.isFinite(axis) && Math.abs(axis) <= 1e9) ? point : null;
}

export default function ClubStudioRegistrationReview({ sourceSha256, labels, points, scale, renderSoleReview }: Props) {
  const [hand, setHand] = useState<'' | 'left' | 'right'>('');
  const [picked, setPicked] = useState<Partial<Record<string, PointForm>>>({});
  const [evidence, setEvidence] = useState({ frame: '', scale: '', fit: '', held: '', limit: '' });
  const [confirmed, setConfirmed] = useState('');
  const [pending, setPending] = useState(false);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const groups: { fit: Pair[]; held_out: Pair[] } = { fit: [], held_out: [] };
  let complete = true;
  for (const [label, item] of Object.entries(picked)) {
    if (!item?.group) continue;
    const point = labels.includes(label) ? points[label] : undefined;
    const facePoint = toPoint(item.axes);
    if (!point || !facePoint) {
      complete = false;
      continue;
    }
    groups[item.group].push({ landmark_id: label, source_xyz: point.modelPoint, face_xyz_mm: facePoint });
  }
  const sources = [evidence.scale, evidence.fit, evidence.held].map((value) => value.trim());
  const limit = Number(evidence.limit);
  const scalePoints = scale ? [...scale.reference.endpoints, ...scale.check.endpoints] : [];
  const sharesScalePoint = groups.held_out.some(({ source_xyz }) =>
    scalePoints.some((point) => point.every((axis, index) => axis === source_xyz[index]))
  );
  const input =
    scale &&
    complete &&
    !sharesScalePoint &&
    groups.fit.length >= 4 &&
    groups.held_out.length >= 3 &&
    sources.every(Boolean) &&
    new Set(sources).size === 3 &&
    evidence.frame.trim() &&
    Number.isFinite(limit) &&
    limit > 0
      ? {
          mesh_sha256: sourceSha256,
          scale: { mesh_sha256: sourceSha256, evidence_id: sources[0], review: scale },
          ...groups,
          evidence: {
            measurement_frame_id: evidence.frame.trim(),
            fit_evidence_id: sources[1],
            held_out_evidence_id: sources[2],
            max_error_mm: limit,
            ...(hand && { face_handedness: hand }),
          },
          confirmed_pairs: true,
        }
      : null;
  const key = input ? JSON.stringify(input) : '';
  const shown = key && confirmed === key && outcome?.key === key ? outcome : null;
  const update = (label: string, value: PointForm) => {
    setPicked((previous) => ({ ...previous, [label]: value }));
    setConfirmed('');
    setOutcome(null);
  };
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!input || confirmed !== key || pending) return;
    setOutcome(null);
    setPending(true);
    try {
      const response = await setupRequest('club-studio-registration-review', input);
      const result: unknown = await response.json();
      if (!isRegistrationReview(result, sourceSha256) || (hand && result.face_handedness !== hand))
        throw new Error('Review did not identify the current mesh and selected face axes.');
      setOutcome({ key, result });
    } catch (error) {
      setOutcome({ key, error: error instanceof Error ? error.message : 'Registration review unavailable.' });
    } finally {
      setPending(false);
    }
  };

  return (
    <details aria-label="Measured landmark registration" className="club-studio-scale-review">
      <summary className="club-studio-title">Review measured landmark registration (optional)</summary>
      <p className="club-studio-note">
        Pick landmarks on the current mesh and independently measure the same points in millimetres. Use one measured
        face frame for both groups. If you measured X toward the toe, Y toward the crown, and Z outward, choose the
        physical club hand below. Otherwise use your independently established right-handed frame. At least four fit
        points must span three dimensions; reserve three different held-out points, not used for scale.
      </p>
      {!scale ? (
        <p>Complete the separate model scale review for the current span picks first.</p>
      ) : (
        <form onSubmit={(event) => void submit(event)}>
          <label className="club-studio-label">
            Measured face axes
            <select
              value={hand}
              onChange={(event) => {
                const value = event.currentTarget.value;
                setHand(value === 'left' || value === 'right' ? value : '');
                setConfirmed('');
                setOutcome(null);
              }}
            >
              <option value="">Independent right-handed frame</option>
              <option value="right">Toe-positive anatomical axes · right-handed club</option>
              <option value="left">Toe-positive anatomical axes · left-handed club</option>
            </select>
          </label>
          {labels.map((label) => {
            const item = picked[label] ?? DEFAULT_POINT;
            return (
              <fieldset key={label} className="club-studio-point-controls">
                <legend>{label}</legend>
                <label>
                  {label} review group
                  <select
                    value={item.group}
                    onChange={(event) => {
                      const choice = event.currentTarget.value;
                      update(label, { ...item, group: choice === 'fit' || choice === 'held_out' ? choice : '' });
                    }}
                  >
                    <option value="">Not used</option>
                    <option value="fit">Fit</option>
                    <option value="held_out">Held-out</option>
                  </select>
                </label>
                {item.group &&
                  (['X', 'Y', 'Z'] as const).map((axis, index) => (
                    <label key={axis}>
                      {label} measured {axis} (mm)
                      <input
                        type="number"
                        step="any"
                        value={item.axes[index]}
                        onChange={(event) => {
                          const axes: PointForm['axes'] = [...item.axes];
                          axes[index] = event.currentTarget.value;
                          update(label, { ...item, axes });
                        }}
                      />
                    </label>
                  ))}
              </fieldset>
            );
          })}
          {(
            [
              ['frame', 'Measured face frame ID'],
              ['scale', 'Scale evidence ID'],
              ['fit', 'Fit measurement evidence ID'],
              ['held', 'Held-out measurement evidence ID'],
              ['limit', 'Registration error limit (mm)'],
            ] as const
          ).map(([name, label]) => (
            <label key={name} className="club-studio-label">
              {label}
              <input
                type={name === 'limit' ? 'number' : 'text'}
                step={name === 'limit' ? 'any' : undefined}
                maxLength={160}
                value={evidence[name]}
                onChange={(event) => {
                  setEvidence({ ...evidence, [name]: event.currentTarget.value });
                  setConfirmed('');
                  setOutcome(null);
                }}
              />
            </label>
          ))}
          {sharesScalePoint && <p>Held-out landmarks cannot also establish or check the scale.</p>}
          <p>
            Complete pairs: {groups.fit.length} fit · {groups.held_out.length} held-out.
          </p>
          <label className="club-studio-label">
            <input
              type="checkbox"
              disabled={!input || pending}
              checked={Boolean(key && confirmed === key)}
              onChange={(event) => {
                setConfirmed(event.currentTarget.checked ? key : '');
                setOutcome(null);
              }}
            />
            I independently measured these labelled matches and reserved the held-out group before fitting.
          </label>
          <button type="submit" disabled={!input || confirmed !== key || pending}>
            Check measured registration
          </button>
          <p role="status">
            {pending ? 'Reviewing paired landmarks…' : shown?.error}
            {shown?.result &&
              `Conditional registration: fit RMS ${shown.result.fit_rms_mm.toPrecision(4)} mm,
              worst ${shown.result.fit_max_error_mm.toPrecision(4)} mm; held-out RMS
              ${shown.result.held_out_rms_mm.toPrecision(4)} mm,
              worst ${shown.result.held_out_max_error_mm.toPrecision(4)} mm.`}
          </p>
        </form>
      )}
      {shown?.result && <ClubStudioCandidateSave key={key} input={key} review={shown.result} />}
      {input && shown?.result && renderSoleReview?.(input, input.evidence.measurement_frame_id)}
      <p className="club-studio-note">
        Not physically validated. A profile attachment is optional and does not enable camera registration or live
        impact.
      </p>
    </details>
  );
}
