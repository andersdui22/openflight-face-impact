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
type OpticalReview = {
  status: 'withheld' | 'candidate_requires_review';
  track_radius_px: number;
  address_track_radius_px: number;
  reason?: string;
  sample_count?: number;
};

type FrameEvidence = {
  frame_index: number;
  frame_state: keyof typeof frameLabels;
  ball_localization: keyof typeof ballLabels;
  marker_evidence: MarkerCounts | null;
  marker_assignment_reason?: 'conflicting_continuity';
  optical_review?: OpticalReview;
};
type StationaryAddressReview = {
  status: 'withheld' | 'stationary_candidate_requires_review';
  reason?: string;
  frame_indexes?: number[];
  supported_sectors?: number;
};

export type SavedContactEvidence = {
  schema: 'openflight-live-contact-evidence-v1';
  endpoints: FrameEvidence[];
  metric_profile_ready: boolean;
  stationary_address_optical_review?: StationaryAddressReview;
  intervening_frames?: { count: number; truncated: boolean; rows: FrameEvidence[] };
};

function FrameDetails({ row }: { row: FrameEvidence }) {
  const counts = row.frame_state === 'distinct_original' ? row.marker_evidence : null;
  const disputed =
    row.frame_state === 'distinct_original' &&
    counts === null &&
    row.marker_assignment_reason === 'conflicting_continuity';
  const optical = row.frame_state === 'distinct_original' ? row.optical_review : undefined;
  return (
    <div>
      <dt>Frame {row.frame_index}</dt>
      <dd>
        {frameLabels[row.frame_state]} · {ballLabels[row.ball_localization]}
      </dd>
      <dd>
        {counts
          ? `${counts.strong_observed} strong observed · ${counts.weak_observed} weak observed · ${counts.estimated} estimated`
          : disputed
            ? 'Marker identities withheld: neighboring tracking evidence assigns the same reflection to different markers.'
            : 'No marker evidence available'}
      </dd>
      {optical && (
        <dd>
          Detector patch radius: {optical.track_radius_px} px (stationary detector radius:{' '}
          {optical.address_track_radius_px} px).{' '}
          {optical.status === 'withheld'
            ? `Original ball rim not corroborated: ${optical.reason ?? 'insufficient image evidence'}.`
            : `Original ball rim candidate: ${optical.sample_count} edge samples, requires review.`}
        </dd>
      )}
    </div>
  );
}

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

  const address = evidence.stationary_address_optical_review;
  const stationary =
    address?.status === 'stationary_candidate_requires_review' &&
    bracket[1] === bracket[0] + 1 &&
    address.frame_indexes?.length === 3 &&
    address.frame_indexes.every((index, i) => index >= 0 && index === bracket[0] - 3 + i) &&
    Number.isInteger(address.supported_sectors) &&
    (address.supported_sectors ?? 0) > 0 &&
    (address.supported_sectors ?? 0) <= 72
      ? address
      : null;
  const gap = evidence.intervening_frames;
  const gapRows =
    gap?.count === bracket[1] - bracket[0] - 1 &&
    Array.isArray(gap.rows) &&
    gap.rows.length === Math.min(8, gap.count) &&
    gap.rows.every((row, i) => row?.frame_index === bracket[0] + i + 1)
      ? gap.rows
      : [];

  return (
    <details key={bracket.join(':')} aria-label="Saved contact evidence">
      <summary>Review departure endpoint evidence</summary>
      <dl>
        {evidence.endpoints.map((row) => (
          <FrameDetails key={row.frame_index} row={row} />
        ))}
      </dl>
      {gapRows.length > 0 && (
        <section aria-label="Frames between departure endpoints">
          <p>Frames between departure endpoints{gap?.truncated ? ` · first ${gapRows.length} of ${gap.count}` : ''}</p>
          <dl>
            {gapRows.map((row) => (
              <FrameDetails key={row.frame_index} row={row} />
            ))}
          </dl>
          <p>Unavailable frame evidence does not prove a missing exposure.</p>
        </section>
      )}
      {stationary && (
        <p>
          Stationary ball rim candidate: {stationary.supported_sectors} repeatable edge sectors in frames{' '}
          {stationary.frame_indexes?.join(', ')}. These are earlier images, not a substitute for either departure frame.
        </p>
      )}
      {address?.status === 'withheld' && typeof address.reason === 'string' && (
        <p>Stationary ball rim not corroborated: {address.reason}.</p>
      )}
      <p>
        {evidence.metric_profile_ready
          ? 'A calibration profile was loaded for this attempt.'
          : 'No calibration profile was ready.'}{' '}
        Tracking evidence is not a verified ball contour, exposure time or physical contact measurement.
      </p>
    </details>
  );
}
