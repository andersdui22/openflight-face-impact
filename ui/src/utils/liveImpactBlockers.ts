const explanations = [
  ['live_calibration_invalid', 'The attached live setup could not be used.'],
  ['no_camera_mode_calibration_candidate', 'No calibration is attached for this camera and mode.'],
  ['no_measured_club_geometry', 'The saved setup does not contain measured club geometry.'],
  ['unbound_physical_marker_geometry', 'The measured markers are not linked to this club’s saved reference.'],
  ['non_adjacent_departure_frames', 'The departure images do not bracket contact on adjacent frames.'],
  ['insufficient_image_plane_tracking', 'Image tracking was insufficient near contact.'],
  ['no_observed_optical_ball_rim', 'The original images did not verify a usable ball outline.'],
  ['no_supported_contact_phase_model', 'A supported contact estimate is not available for the departure interval.'],
  ['unsupported_live_contact_evidence', 'The available contact evidence did not support an impact result.'],
] as const;

export function liveImpactBlockerExplanations(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return explanations.filter(([code]) => value.includes(code)).map(([, text]) => text);
}
