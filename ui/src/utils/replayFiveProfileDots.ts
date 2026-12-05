import type { RealShotReport } from '../components/RealShotTrackingSummary';

type State = 'observed' | 'weak_observed' | 'estimated';

export function replayFiveProfileDots(report: RealShotReport | undefined, index: number) {
  const matches = (report?.shots ?? []).flatMap((shot) => {
    const local = shot.local_clubhead;
    if (local?.marker_count !== 5 || local.anchor_index == null) return [];
    return local.frames.filter(
      (frame) => frame.index === index && ['matched_full', 'matched_partial'].includes(frame.status)
    );
  });
  const [frame] = matches;
  if (matches.length !== 1 || frame?.positions_px?.length !== 5 || frame.marker_evidence?.length !== 5) return null;
  const states = frame.marker_evidence as State[];
  if (
    frame.observed?.length !== 5 ||
    frame.positions_px.some((point) => !Array.isArray(point) || point.length !== 2 || !point.every(Number.isFinite)) ||
    states.some(
      (state, i) =>
        !['observed', 'weak_observed', 'estimated'].includes(state) || frame.observed[i] !== (state !== 'estimated')
    )
  )
    return null;
  return frame.positions_px.map(([x, y], i) => ({ x, y, state: states[i], slot: i + 1 }));
}
