import { SavedLiveContactEvidence, type SavedContactEvidence } from './SavedLiveContactEvidence';

export type LiveSetupArea = 'clubs' | 'calibration' | 'recording';

type Props = {
  bracket: [number, number];
  reason: string | null;
  blockers?: string[];
  evidence?: SavedContactEvidence;
  clubAssigned: boolean;
  hasOriginal: boolean;
  onOpenSetup?: (area: LiveSetupArea) => void;
};

function nextStep({ blockers = [], clubAssigned, hasOriginal }: Props): {
  text: string;
  action?: { area: LiveSetupArea; label: string };
} {
  if (!clubAssigned)
    return {
      text: 'Select a club before your next shot so OpenFlight can load its calibration.',
      action: { area: 'clubs', label: 'Open club library' },
    };
  if (blockers.includes('live_calibration_invalid') || blockers.includes('no_camera_mode_calibration_candidate'))
    return {
      text: 'This club needs calibration that matches the current camera and recording mode.',
      action: { area: 'calibration', label: 'Open calibration' },
    };
  if (blockers.includes('unbound_physical_marker_geometry') || blockers.includes('no_measured_club_geometry'))
    return {
      text: 'The measured marker positions are not linked to this club’s saved image reference.',
      action: { area: 'clubs', label: 'Open club setup' },
    };
  const reason = blockers.includes('non_adjacent_departure_frames')
    ? 'The ball’s departure is bracketed, but the original images do not support contact on adjacent frames.'
    : 'The available ball or club images do not support a reliable contact result.';
  return hasOriginal
    ? { text: reason + ' Open the original clip to review it.' }
    : {
        text: reason + ' You can choose to keep the original images for a later run.',
        action: { area: 'recording', label: 'Open recording settings' },
      };
}

export function LiveImpactWithheldNotice(props: Props) {
  const { text, action } = nextStep(props);
  return (
    <section aria-label="Saved shot without a measured impact point">
      <p>
        <strong>Shot saved without a measured impact point.</strong> {text}
      </p>
      {action && props.onOpenSetup && (
        <button type="button" onClick={() => props.onOpenSetup?.(action.area)}>
          {action.label}
        </button>
      )}
      <details>
        <summary>Why no impact point?</summary>
        <p>Ball departure: frames {props.bracket.join(' → ')}. This is not a measured contact time.</p>
        {props.reason && <p>{props.reason}</p>}
        <SavedLiveContactEvidence evidence={props.evidence} bracket={props.bracket} />
      </details>
    </section>
  );
}
