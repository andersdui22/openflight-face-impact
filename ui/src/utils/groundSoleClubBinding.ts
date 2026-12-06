import type { ClubMarkerProfile } from '../components/RealShotClubProfiles';

export function groundSoleClubBinding(playerId: string, clubId: string, club: ClubMarkerProfile) {
  return JSON.stringify([
    playerId,
    clubId,
    club.club,
    club.camera_identity,
    club.mode,
    club.reference_px,
    club.calibration_json,
    club.live_metric_setup,
  ]);
}

export function studioSoleMatchesClubAxes(
  club: 'left' | 'right' | undefined,
  sole: 'left' | 'right' | null | undefined
) {
  return sole == null ? club !== 'right' : sole === club;
}
