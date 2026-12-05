import { useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import './RealShotGroundSoleReview.css';
import { measuredSoleDraft, type MeasuredSoleRow, type MeasuredSoleSetup } from '../utils/measuredSoleDraft';

const blankRow = (): MeasuredSoleRow => ({ id: '', primary: ['', '', ''], repeat: ['', '', ''] });
const axes = ['X', 'Y', 'Z'] as const;
const initial: MeasuredSoleSetup = {
  measurementFrame: '',
  primaryEvidence: '',
  repeatEvidence: '',
  tolerance: '',
  completeContactRegion: false,
};
export type GroundSoleInput = ReturnType<typeof measuredSoleDraft>;
type SoleReview = { count: number; maximum: number; rms: number; input: GroundSoleInput };

export function RealShotGroundSoleReview({ onUse }: { onUse?: (sole: GroundSoleInput) => void }) {
  const [rows, setRows] = useState<MeasuredSoleRow[]>(() => Array.from({ length: 3 }, blankRow));
  const [setup, setSetup] = useState(initial);
  const [review, setReview] = useState<SoleReview>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  function clear() {
    setReview(undefined);
    setError('');
  }

  function change(row: number, patch: (entry: MeasuredSoleRow) => MeasuredSoleRow) {
    clear();
    setRows((current) => current.map((entry, index) => (index === row ? patch(entry) : entry)));
  }

  async function check() {
    clear();
    setBusy(true);
    try {
      const draft = measuredSoleDraft(rows, setup);
      const response = await setupRequest('ground-measured-sole-review', draft);
      const result = await response.json();
      if (
        result?.schema !== 'openflight-ground-measured-sole-review-v1' ||
        result.archived !== false ||
        result.physically_validated !== false ||
        result.measurement_frame_id !== draft.protocol.measurement_frame_id ||
        result.primary_evidence_id !== draft.protocol.primary_evidence_id ||
        result.repeat_evidence_id !== draft.protocol.repeat_evidence_id ||
        JSON.stringify(result.point_ids) !== JSON.stringify(draft.primary.map((point) => point.point_id)) ||
        ![result.repeat_max_mm, result.repeat_rms_mm].every((n) => Number.isFinite(n) && n >= 0)
      )
        throw new Error('Review did not match the two named sets of measured points.');
      setReview({ count: rows.length, maximum: result.repeat_max_mm, rms: result.repeat_rms_mm, input: draft });
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Sole measurement review failed.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="ground-sole-review" aria-label="Measured club sole review">
      <summary>Review measured sole points without a 3D scan</summary>
      <p>
        Use the same measured face coordinate system as the marks on this club. Enter an independent repeat of each
        physical point. This does not calculate ground contact.
      </p>
      <fieldset disabled={busy}>
        <legend>Measurement provenance</legend>
        <div className="ground-sole-review__provenance impact-controls__fields">
          {(
            [
              ['measurementFrame', 'Common measured face frame'],
              ['primaryEvidence', 'Original measurement name'],
              ['repeatEvidence', 'Independent repeat name'],
              ['tolerance', 'Maximum repeat disagreement (mm)'],
            ] as const
          ).map(([field, label]) => (
            <label key={field}>
              {label}{' '}
              <input
                maxLength={160}
                value={setup[field]}
                onChange={(event) => {
                  clear();
                  setSetup({ ...setup, [field]: event.target.value });
                }}
              />
            </label>
          ))}
        </div>
        <div
          className="ground-sole-review__points impact-controls__fields"
          role="region"
          aria-label="Sole point measurements"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">Point</th>
                {['First', 'Repeat'].flatMap((set) =>
                  axes.map((axis) => (
                    <th scope="col" key={set + axis}>
                      {set} {axis} (mm)
                    </th>
                  ))
                )}
              </tr>
            </thead>
            <tbody>
              {rows.map((entry, index) => (
                <tr key={index}>
                  <th scope="row">
                    <input
                      aria-label={`Sole point ${index + 1} name`}
                      size={10}
                      value={entry.id}
                      onChange={(event) => change(index, (row) => ({ ...row, id: event.target.value }))}
                    />
                  </th>
                  {(['primary', 'repeat'] as const).flatMap((kind) =>
                    axes.map((axis, coordinate) => (
                      <td key={kind + axis}>
                        <input
                          aria-label={`Sole point ${index + 1} ${kind} ${axis} (mm)`}
                          size={6}
                          inputMode="decimal"
                          value={entry[kind][coordinate]}
                          onChange={(event) =>
                            change(index, (row) => {
                              const next = [...row[kind]] as MeasuredSoleRow[typeof kind];
                              next[coordinate] = event.target.value;
                              return { ...row, [kind]: next };
                            })
                          }
                        />
                      </td>
                    ))
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="impact-controls__fields ground-sole-review__row-actions">
          <button
            type="button"
            disabled={rows.length >= 64}
            onClick={() => {
              clear();
              setRows([...rows, blankRow()]);
            }}
          >
            Add sole point
          </button>{' '}
          <button
            type="button"
            disabled={rows.length <= 3}
            onClick={() => {
              clear();
              setRows(rows.slice(0, -1));
            }}
          >
            Remove last point
          </button>
        </div>
        <label className="ground-sole-review__confirmation">
          <input
            type="checkbox"
            checked={setup.completeContactRegion}
            onChange={(event) => {
              clear();
              setSetup({ ...setup, completeContactRegion: event.target.checked });
            }}
          />{' '}
          I confirmed that the points span the contact-capable sole region.
        </label>
      </fieldset>
      <div className="impact-controls__fields">
        <button type="button" disabled={busy} onClick={() => void check()}>
          {busy ? 'Reviewing points…' : 'Review sole measurements without saving'}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {review && (
        <div>
          <p role="status">
            {review.count} named points reviewed · repeat RMS {review.rms.toFixed(2)} mm, maximum{' '}
            {review.maximum.toFixed(2)} mm. Repeat agreement only; not a physical validation or ground result. Nothing
            was saved.
          </p>
          {onUse && (
            <button type="button" onClick={() => onUse(review.input)}>
              Use reviewed sole for Ground replay
            </button>
          )}
        </div>
      )}
    </details>
  );
}
