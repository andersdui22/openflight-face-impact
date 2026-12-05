import { useState, type FormEvent, type ReactNode } from 'react';

import {
  reviewLocalClubMeshScale,
  type MeshScaleInput,
  type MeshScaleReview,
  type MeshScaleSpan,
} from '../services/clubStudioMesh';
import type { MeshPick } from './clubStudioPreview';

type Props = {
  labels: readonly string[];
  points: Readonly<Partial<Record<string, MeshPick>>>;
  renderAdditionalReview?: (scale: MeshScaleInput | null) => ReactNode;
};
type SpanForm = { start: string; end: string; reading: string };
type ReviewState = { key: string; result?: MeshScaleReview; error?: string };

const EMPTY_SPAN: SpanForm = { start: '', end: '', reading: '' };

function positiveNumber(value: string): number | null {
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? number : null;
}

function toSpan(form: SpanForm, points: Props['points']): MeshScaleSpan | null {
  const start = points[form.start];
  const end = points[form.end];
  const reading = positiveNumber(form.reading);
  return start && end && reading !== null
    ? { endpoints: [start.modelPoint, end.modelPoint], measured_mm: reading }
    : null;
}

function SpanFields({
  name,
  form,
  labels,
  onChange,
}: {
  name: string;
  form: SpanForm;
  labels: readonly string[];
  onChange: (form: SpanForm) => void;
}) {
  return (
    <fieldset className="club-studio-point-controls">
      <legend>{name} span</legend>
      <label>
        {name} start
        <select
          required
          value={form.start}
          onChange={(event) => onChange({ ...form, start: event.currentTarget.value })}
        >
          <option value="">Choose a picked point</option>
          {labels.map((label) => (
            <option key={label}>{label}</option>
          ))}
        </select>
      </label>
      <label>
        {name} end
        <select required value={form.end} onChange={(event) => onChange({ ...form, end: event.currentTarget.value })}>
          <option value="">Choose a picked point</option>
          {labels.map((label) => (
            <option key={label}>{label}</option>
          ))}
        </select>
      </label>
      <label>
        {name} measured length (mm)
        <input
          required
          type="number"
          step="any"
          min="0"
          value={form.reading}
          onChange={(event) => onChange({ ...form, reading: event.currentTarget.value })}
        />
      </label>
    </fieldset>
  );
}

export default function ClubStudioScaleReview({ labels, points, renderAdditionalReview }: Props) {
  const [reference, setReference] = useState(EMPTY_SPAN);
  const [check, setCheck] = useState(EMPTY_SPAN);
  const [limit, setLimit] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [review, setReview] = useState<ReviewState | null>(null);
  const [pending, setPending] = useState(false);

  const referenceSpan = toSpan(reference, points);
  const checkSpan = toSpan(check, points);
  const budget = positiveNumber(limit);
  const distinct = new Set([reference.start, reference.end, check.start, check.end]).size === 4;
  const input: MeshScaleInput | null =
    referenceSpan && checkSpan && distinct && budget !== null
      ? { reference: referenceSpan, check: checkSpan, max_error_mm: budget, confirmed_readings: true }
      : null;
  const key = input ? JSON.stringify([reference.start, reference.end, check.start, check.end, input]) : '';
  const canSubmit = Boolean(input && key && confirmation === key);
  const displayed = review?.key === key && canSubmit ? review : null;

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!input || !canSubmit || pending) return;
    setPending(true);
    setReview(null);
    try {
      setReview({ key, result: await reviewLocalClubMeshScale(input) });
    } catch (error) {
      setReview({ key, error: error instanceof Error ? error.message : 'Scale review unavailable.' });
    } finally {
      setPending(false);
    }
  };

  return (
    <details aria-label="Model scale review" className="club-studio-scale-review">
      <summary className="club-studio-title">Review model scale (optional)</summary>
      <p className="club-studio-note">
        Pick four distinct points from this model. Independently measure both corresponding straight-line spans on the
        real club. Enter a positive limit for the difference allowed on the check span before requesting a review.
      </p>
      {labels.length < 4 ? (
        <p>Place at least four annotations to enable scale review.</p>
      ) : (
        <form onSubmit={(event) => void submit(event)}>
          <SpanFields name="Reference" form={reference} labels={labels} onChange={setReference} />
          <SpanFields name="Check" form={check} labels={labels} onChange={setCheck} />
          <label className="club-studio-label">
            Check discrepancy limit (mm)
            <input
              required
              type="number"
              min="0"
              step="any"
              value={limit}
              onChange={(event) => setLimit(event.currentTarget.value)}
            />
          </label>
          {!distinct && [reference.start, reference.end, check.start, check.end].every(Boolean) && (
            <p>Choose four distinct labelled points.</p>
          )}
          <label className="club-studio-label">
            <input
              type="checkbox"
              disabled={!input || pending}
              checked={canSubmit}
              onChange={(event) => setConfirmation(event.currentTarget.checked ? key : '')}
            />
            I entered two independent readings for these specific points and chose the check limit before review.
          </label>
          <button type="submit" disabled={!canSubmit || pending}>
            Check entered scale
          </button>
          <p role="status">
            {pending ? 'Reviewing entered spans…' : displayed?.error}
            {displayed?.result && (
              <>
                Candidate only: {displayed.result.mm_per_source_unit.toPrecision(5)} mm per source unit. Check
                discrepancy: {displayed.result.check_discrepancy_mm.toPrecision(5)} mm (entered limit{' '}
                {displayed.result.max_error_mm} mm).
              </>
            )}
          </p>
          <p className="club-studio-note">
            No physical verification, profile save, camera registration or impact measurement.
          </p>
        </form>
      )}
      {renderAdditionalReview?.(displayed?.result ? input : null)}
    </details>
  );
}
