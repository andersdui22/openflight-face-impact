import { useEffect, useState } from 'react';
import { setupRequest } from '../utils/faceImpactCameraSetupRequest';
import type { ClubMarkerProfile } from '../components/RealShotClubProfiles';
import type { MarkerGeometrySidecar } from '../components/RealShotMarkerGeometryReview';

export type SavedMarkerReviewStatus = 'missing' | 'checking' | 'matches' | 'stale' | 'unavailable';

export function useSavedMarkerReviewStatus(
  playerId: string | undefined,
  clubId: string | undefined,
  profile: ClubMarkerProfile | undefined,
  sidecar: MarkerGeometrySidecar | undefined,
  enabled: boolean
): SavedMarkerReviewStatus {
  const scope =
    playerId && clubId && profile && sidecar
      ? JSON.stringify({ player_id: playerId, club_id: clubId, profile, sidecar })
      : '';
  const [checked, setChecked] = useState<{
    scope: string;
    state: Exclude<SavedMarkerReviewStatus, 'missing' | 'checking'>;
  }>();
  useEffect(() => {
    if (!scope || !enabled) return;
    const request = new AbortController();
    setupRequest('club-marker-geometry-review-status', JSON.parse(scope), request.signal)
      .then((response) => response.json())
      .then((result) => {
        if (!request.signal.aborted)
          setChecked({ scope, state: result.matches_profile === true ? 'matches' : 'stale' });
      })
      .catch(() => {
        if (!request.signal.aborted) setChecked({ scope, state: 'unavailable' });
      });
    return () => request.abort();
  }, [scope, enabled]);
  return !sidecar ? 'missing' : checked?.scope === scope ? checked.state : 'checking';
}
