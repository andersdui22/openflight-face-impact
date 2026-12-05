import type { RealShotReport } from '../components/RealShotTrackingSummary';

type Frame = { index: number; sha256?: string; driver_sample?: { discontinuity?: boolean } | null };
export type OpticalAddressProposal = {
  first: number;
  count: number;
  x: number;
  y: number;
  radius: number;
};

const median = (values: number[]) => [...values].sort((a, b) => a - b)[1];

export function opticalAddressProposal(
  recording: { id: string; frames: Frame[]; mode: { width: number; height: number } },
  analysis: {
    recording_id?: string;
    frames: { index: number; payload_sha256?: string; delivery_sequence_delta: number | null }[];
    real_shot_tracking?: RealShotReport;
  } | null,
  activeIndex: number
): OpticalAddressProposal | undefined {
  const report = analysis?.real_shot_tracking;
  if (
    !analysis ||
    analysis.recording_id !== recording.id ||
    report?.evidence_class !== 'unverified_image_sequence' ||
    report.physically_validated !== false ||
    report.sensor_exposure_known !== false ||
    !report.frames
  )
    return;
  const events = report.shots.filter(
    ({ departure_bracket_indexes: bracket }) =>
      bracket && (report.shots.length === 1 || (activeIndex >= bracket[0] - 2 && activeIndex <= bracket[1]))
  );
  const bracket = events.length === 1 ? events[0].departure_bracket_indexes : undefined;
  if (
    !bracket ||
    !bracket.every(Number.isSafeInteger) ||
    bracket[0] < 2 ||
    bracket[1] <= bracket[0] ||
    bracket[1] >= recording.frames.length
  )
    return;
  const first = bracket[0] - 2;
  const hashes = new Set<string>();
  const points = [];
  for (let index = first; index <= bracket[0]; index++) {
    const raw = recording.frames[index];
    const observed = report.frames[index];
    const decoded = analysis.frames[index];
    const ball = observed?.ball;
    if (
      raw?.index !== index ||
      !raw.sha256 ||
      !/^[a-f0-9]{64}$/.test(raw.sha256) ||
      hashes.has(raw.sha256) ||
      raw.driver_sample?.discontinuity === true ||
      decoded?.index !== index ||
      decoded.payload_sha256 !== raw.sha256 ||
      (index !== first && decoded.delivery_sequence_delta != null && decoded.delivery_sequence_delta !== 1) ||
      observed?.index !== index ||
      observed.duplicate !== false ||
      !['configured', 'dim_ir'].includes(observed.ball_source ?? '') ||
      !ball ||
      ![ball.x, ball.y, ball.radius].every(Number.isFinite) ||
      ball.radius < 8 ||
      ball.radius > 128 ||
      ball.x < ball.radius ||
      ball.y < ball.radius ||
      ball.x + ball.radius >= recording.mode.width ||
      ball.y + ball.radius >= recording.mode.height
    )
      return;
    hashes.add(raw.sha256);
    points.push(ball);
  }
  const x = median(points.map((point) => point.x));
  const y = median(points.map((point) => point.y));
  const radius = median(points.map((point) => point.radius));
  if (
    points.some(
      (point) =>
        Math.hypot(point.x - x, point.y - y) > Math.max(2, radius * 0.35) ||
        Math.abs(point.radius - radius) > radius * 0.2
    )
  )
    return;
  return { first, count: points.length, x, y, radius };
}
