import { useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';

type PatternReview = {
  full: string;
  single_omissions: { missing_slot: number; status: string }[];
};

export function ClubMarkerPatternReview({
  readReference,
  disabled,
}: {
  readReference: () => { club: string; width: number; height: number; reference_px: [number, number][] };
  disabled: boolean;
}) {
  const [result, setResult] = useState<PatternReview>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function check() {
    setBusy(true);
    setResult(undefined);
    setError('');
    try {
      const response = await setupRequest('club-marker-pattern-review', readReference());
      setResult(await response.json());
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not check the reference marker pattern.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <button type="button" disabled={disabled || busy} onClick={() => void check()}>
        {busy ? 'Checking pattern…' : 'Check reference marker pattern'}
      </button>
      {error && <p role="alert">{error}</p>}
      {result && (
        <div role="status" aria-label="Reference marker pattern">
          <p>
            {result.full === 'matched_full'
              ? 'All dots: distinct assignments in this reference view.'
              : 'All dots: assignments are not unique in this reference view.'}
          </p>
          <p>
            One dot hidden:{' '}
            {result.single_omissions.filter((caseResult) => caseResult.status === 'matched_partial').length}/
            {result.single_omissions.length} unique assignments.
          </p>
          {result.single_omissions.some((caseResult) => caseResult.status !== 'matched_partial') && (
            <p>
              Check alternate views if assignments are unclear when dots{' '}
              {result.single_omissions
                .filter((caseResult) => caseResult.status !== 'matched_partial')
                .map((caseResult) => caseResult.missing_slot)
                .join(', ')}{' '}
              are hidden individually.
            </p>
          )}
          <p>Simulated visibility at this reference scale only. This does not save or validate calibration.</p>
        </div>
      )}
    </div>
  );
}
