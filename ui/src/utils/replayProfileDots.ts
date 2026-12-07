import type { RealShotReport } from '../components/RealShotTrackingSummary';

type State = 'observed' | 'weak_observed' | 'estimated';

export function replayProfileObservation(report: RealShotReport | undefined, index: number, markerCount: 4 | 5) {
  const matches = (report?.shots ?? []).flatMap((shot) => {
    const local = shot.local_clubhead;
    if (local?.marker_count !== markerCount || local.anchor_index == null) return [];
    return local.frames.filter(
      (frame) => frame.index === index && ['matched_full', 'matched_partial'].includes(frame.status)
    );
  });
  const [frame] = matches;
  if (
    matches.length !== 1 ||
    frame?.positions_px?.length !== markerCount ||
    frame.marker_evidence?.length !== markerCount
  )
    return null;
  const states = frame.marker_evidence as State[];
  if (
    frame.observed?.length !== markerCount ||
    frame.positions_px.some((point) => !Array.isArray(point) || point.length !== 2 || !point.every(Number.isFinite)) ||
    states.some(
      (state, i) =>
        !['observed', 'weak_observed', 'estimated'].includes(state) || frame.observed[i] !== (state !== 'estimated')
    )
  )
    return null;
  const observedCount = states.filter((state) => state === 'observed').length;
  const center = frame.image_plane_center_px;
  const angle = frame.angle_relative_to_anchor_deg;
  return {
    dots: frame.positions_px.map(([x, y], i) => ({ x, y, state: states[i], slot: i + 1 })),
    imagePose:
      Array.isArray(center) &&
      center.length === 2 &&
      center.every(Number.isFinite) &&
      typeof angle === 'number' &&
      Number.isFinite(angle) &&
      Math.abs(angle) <= 180 &&
      observedCount >= 3
        ? { center, angle }
        : null,
    reacquiredObservedCount:
      frame.candidate_policy === 'club_profile_geometric_reacquisition' && observedCount >= 4 ? observedCount : null,
  };
}
