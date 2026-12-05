export type GroundClearanceSample = {
  frame_index: number;
  clearance_mm: number;
  ball_relative_min_mm: number;
  ball_relative_max_mm: number;
};

export function parseGroundClearanceSamples(input: unknown): GroundClearanceSample[] {
  if (!Array.isArray(input) || input.length < 2 || input.length > 32) return [];
  const samples = input as GroundClearanceSample[];
  const valid = samples.every(
    (row, index) =>
      row &&
      Number.isSafeInteger(row.frame_index) &&
      row.frame_index >= 0 &&
      (index === 0 || row.frame_index === samples[index - 1].frame_index + 1) &&
      [row.clearance_mm, row.ball_relative_min_mm, row.ball_relative_max_mm].every(
        (value) => Number.isFinite(value) && Math.abs(value) <= 1e5
      ) &&
      row.ball_relative_min_mm <= row.ball_relative_max_mm
  );
  return valid ? samples : [];
}
