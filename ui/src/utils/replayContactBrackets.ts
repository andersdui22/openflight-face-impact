type SavedOriginals = {
  id: string;
  frames: { index: number; sha256?: string; driver_sample?: { discontinuity?: boolean } | null }[];
};
type ReplayAnalysis = {
  recording_id?: string;
  frames?: {
    index: number;
    payload_sha256?: string;
    duplicate_of_index?: number | null;
    delivery_sequence_delta?: number | null;
  }[];
  real_shot_tracking?: {
    evidence_class: string;
    physically_validated: boolean;
    sensor_exposure_known: boolean;
    shots: { shot_number: number; departure_bracket_indexes?: [number, number]; departure_confirmed_index?: number }[];
    frames?: { index: number; duplicate: boolean }[];
  };
};
export type ReplayContactBracket = { first: number; last: number; shot: number };

const sha = (value: string | undefined) => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);

export function replayContactBrackets(
  recording: SavedOriginals,
  analysis?: ReplayAnalysis | null
): ReplayContactBracket[] {
  const report = analysis?.real_shot_tracking;
  if (
    !analysis ||
    !report ||
    analysis.recording_id !== recording.id ||
    report.evidence_class !== 'unverified_image_sequence' ||
    report.physically_validated !== false ||
    report.sensor_exposure_known !== false ||
    !report.frames
  )
    return [];
  const observations = new Map(report.frames.map((frame) => [frame.index, frame.duplicate]));
  const delivery = new Map(analysis.frames?.map((row) => [row.index, row]));
  const offered = new Set<number>();
  const pairs: ReplayContactBracket[] = [];
  for (const event of report.shots) {
    if (!Array.isArray(event.departure_bracket_indexes) || event.departure_bracket_indexes.length !== 2) continue;
    const [first, last] = event.departure_bracket_indexes;
    const before = recording.frames[first];
    const after = recording.frames[last];
    const confirmed = event.departure_confirmed_index;
    const prior = delivery.get(first);
    const next = delivery.get(last);
    if (
      !Number.isSafeInteger(first) ||
      first < 0 ||
      last !== first + 1 ||
      typeof confirmed !== 'number' ||
      !Number.isSafeInteger(confirmed) ||
      confirmed < last ||
      confirmed >= recording.frames.length ||
      !Number.isSafeInteger(event.shot_number) ||
      event.shot_number < 1 ||
      before?.index !== first ||
      after?.index !== last ||
      !sha(before.sha256) ||
      !sha(after.sha256) ||
      before.sha256 === after.sha256 ||
      before.sha256 !== prior?.payload_sha256 ||
      after.sha256 !== next?.payload_sha256 ||
      after.driver_sample?.discontinuity === true ||
      observations.get(first) !== false ||
      observations.get(last) !== false ||
      observations.get(confirmed) !== false ||
      prior?.duplicate_of_index != null ||
      next?.duplicate_of_index != null ||
      (next?.delivery_sequence_delta != null && next.delivery_sequence_delta !== 1) ||
      offered.has(first)
    )
      continue;
    offered.add(first);
    pairs.push({ first, last, shot: event.shot_number });
  }
  return pairs.sort((a, b) => a.first - b.first);
}
