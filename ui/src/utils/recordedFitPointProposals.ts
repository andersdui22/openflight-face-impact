type Receipt = { index: number; frame_sha256: string };
export type FitPoint = { landmark_id: string; pixel_xy: [number, number] | null };

export const isFittingSample = (label: string) => /^surface-[1-8]$/.test(label);

export function readFitPointProposals(
  wire: unknown,
  expected: { recordingId: string; source: Receipt; target: Receipt; roles: string[]; imageSize: [number, number] }
): FitPoint[] {
  const result = wire as {
    schema?: string;
    recording_id?: string;
    source?: Receipt;
    target?: Receipt;
    evidence_class?: string;
    physically_validated?: boolean;
    observation_saved?: boolean;
    proposals?: FitPoint[];
  } | null;
  const same = (value: Receipt | undefined, reference: Receipt) =>
    value?.index === reference.index && value.frame_sha256 === reference.frame_sha256;
  if (
    result?.schema !== 'openflight-recorded-surface-fit-proposal-v1' ||
    result.recording_id !== expected.recordingId ||
    !same(result.source, expected.source) ||
    !same(result.target, expected.target) ||
    result.evidence_class !== 'suggested_correspondence_requires_review' ||
    result.physically_validated !== false ||
    result.observation_saved !== false ||
    !Array.isArray(result.proposals) ||
    result.proposals.length !== expected.roles.length
  )
    throw new Error('The suggestions did not match the two original fitting frames.');
  const seen = new Set<string>();
  for (const row of result.proposals) {
    if (
      !row ||
      !isFittingSample(row.landmark_id) ||
      !expected.roles.includes(row.landmark_id) ||
      seen.has(row.landmark_id) ||
      (row.pixel_xy !== null &&
        (!Array.isArray(row.pixel_xy) ||
          row.pixel_xy.length !== 2 ||
          !row.pixel_xy.every(
            (value, axis) => Number.isInteger(value) && value >= 0 && value < expected.imageSize[axis]
          )))
    )
      throw new Error('A returned fit point suggestion was invalid.');
    seen.add(row.landmark_id);
  }
  return result.proposals;
}
