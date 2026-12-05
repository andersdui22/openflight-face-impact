const frameLabels = {
  distinct_original: 'Distinct retained frame',
  duplicate: 'Duplicate frame',
  unavailable: 'Frame evidence unavailable',
};

const ballLabels = {
  configured: 'Configured detector track',
  dim_ir: 'Low-light track hint (dim IR)',
  ambiguous: 'Ambiguous ball localization',
  not_detected: 'No ball track detected',
  unavailable: 'Ball localization unavailable',
};

type MarkerCounts = { strong_observed: number; weak_observed: number; estimated: number };
export type SavedContactEvidence = {
  schema: 'openflight-live-contact-evidence-v1';
  endpoints: {
    frame_index: number;
    frame_state: keyof typeof frameLabels;
    ball_localization: keyof typeof ballLabels;
    marker_evidence: MarkerCounts | null;
  }[];
  metric_profile_ready: boolean;
};

export function SavedLiveContactEvidence({
  evidence,
  bracket,
}: {
  evidence?: SavedContactEvidence;
  bracket?: [number, number];
}) {
  if (
    evidence?.schema !== 'openflight-live-contact-evidence-v1' ||
    !bracket ||
    !Array.isArray(evidence.endpoints) ||
    evidence.endpoints.length !== 2 ||
    !evidence.endpoints.every((row, i) => row?.frame_index === bracket[i])
  ) {
    return null;
  }

  return (
    <details key={bracket.join(':')} aria-label="Saved contact evidence">
      <summary>Review departure endpoint evidence</summary>
      <dl>
        {evidence.endpoints.map((row) => {
          const counts = row.frame_state === 'distinct_original' ? row.marker_evidence : null;
          return (
            <div key={row.frame_index}>
              <dt>Frame {row.frame_index}</dt>
              <dd>
                {frameLabels[row.frame_state]} · {ballLabels[row.ball_localization]}
              </dd>
              <dd>
                {counts
                  ? `${counts.strong_observed} strong observed · ${counts.weak_observed} weak observed · ${counts.estimated} estimated`
                  : 'No marker evidence available'}
              </dd>
            </div>
          );
        })}
      </dl>
      <p>
        {evidence.metric_profile_ready
          ? 'A calibration profile was loaded for this attempt.'
          : 'No calibration profile was ready.'}{' '}
        Tracking evidence is not a verified ball contour, exposure time or physical contact measurement.
      </p>
    </details>
  );
}
