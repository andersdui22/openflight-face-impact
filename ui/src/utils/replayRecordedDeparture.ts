type ReceiptFrame = { index: number; sha256?: string; original_export_frame_index?: number };

type DepartureRecording = {
  frames: readonly ReceiptFrame[];
  automatic_shot?: {
    replay_departure_bracket_indexes?: readonly [number, number];
    replay_confirmation_frame_index?: number;
  };
};

/** The saved bracket is a navigation hint, not an observed contact timestamp. */
export function savedDeparture(recording: DepartureRecording | null) {
  const hint = recording?.automatic_shot?.replay_departure_bracket_indexes;
  if (!Array.isArray(hint) || hint.length !== 2 || !recording) return undefined;
  const [before, after] = hint;
  if (
    !Number.isInteger(before) ||
    !Number.isInteger(after) ||
    before < 0 ||
    before >= after ||
    recording.frames[before]?.index !== before ||
    recording.frames[after]?.index !== after
  )
    return undefined;
  return [before, after] as const;
}

export function savedDepartureConfirmation(recording: DepartureRecording | null) {
  const bracket = savedDeparture(recording);
  const confirm = recording?.automatic_shot?.replay_confirmation_frame_index;
  if (
    !recording ||
    !bracket ||
    typeof confirm !== 'number' ||
    !Number.isInteger(confirm) ||
    bracket[1] !== bracket[0] + 1 ||
    confirm !== bracket[1] + 1
  )
    return undefined;
  const frame = recording.frames[confirm];
  return frame?.index === confirm && frame.sha256 && /^[a-f0-9]{64}$/.test(frame.sha256) ? frame : undefined;
}
