import type { CSSProperties } from 'react';

type ClubheadFrame = {
  index: number;
  status: string;
  observed: boolean[];
  positions_px?: [number, number][];
  marker_evidence?: string[];
  image_plane_center_px: [number, number] | null;
  angle_relative_to_anchor_deg: number | null;
  candidate_policy?: string;
  marker_assignment_reason?: string;
};

export type RealShotSummary = {
  shot_number: number;
  contact_frame_estimate: number | null;
  departure_bracket_indexes?: [number, number];
  departure_confirmed_index?: number;
  local_clubhead?: {
    anchor_index: number | null;
    angle_reference?: string;
    frames: ClubheadFrame[];
    marker_count?: number;
    club?: string;
    club_calibration_candidate?: { has_measured_geometry: boolean } | null;
  };
  contact_pose_2d?: {
    withheld_reason?: string;
    estimate: {
      center_px: [number, number];
      angle_relative_to_anchor_deg: number;
    } | null;
  };
  coordinate_status: string;
  face_u: number | null;
  face_v: number | null;
  x_mm: number | null;
  y_mm: number | null;
  physically_validated: boolean;
};

export type RealShotReport = {
  evidence_class: string;
  physically_validated: boolean;
  sensor_exposure_known: boolean;
  luma_frame_counts?: {
    reviewed: number;
    unique: number;
    repeated: number;
    distinct_payloads_with_repeated_luma: number;
  };
  shots: RealShotSummary[];
  frames?: {
    index: number;
    duplicate: boolean;
    ball_source?: string;
    ball?: { x: number; y: number; radius: number } | null;
  }[];
};

const caption: CSSProperties = { color: 'var(--color-text-muted)', margin: '0 0 var(--space-sm)' };

function diagram(shot: RealShotSummary) {
  if (shot.face_u == null || shot.face_v == null) return null;
  const inside = shot.face_u >= 0 && shot.face_u <= 1 && shot.face_v >= 0 && shot.face_v <= 1;
  const x = 12 + shot.face_u * 96;
  const y = 12 + shot.face_v * 56;
  return (
    <svg viewBox="0 0 120 80" role="img" aria-label={`Shot ${shot.shot_number} image-plane diagram`} width="180">
      <rect x="12" y="12" width="96" height="56" fill="var(--color-bg)" stroke="var(--color-text-muted)" />
      {inside && <circle cx={x} cy={y} r="4" fill="var(--color-accent)" data-testid="image-plane-impact" />}
    </svg>
  );
}

function contactLabel(shot: RealShotSummary) {
  if (shot.contact_frame_estimate != null) {
    const bracket = shot.departure_bracket_indexes;
    const interval = bracket ? ` (departure bracket ${bracket.join('–')})` : '';
    return `estimated contact frame ${shot.contact_frame_estimate.toFixed(2)}${interval}`;
  }
  const bracket = shot.departure_bracket_indexes;
  return bracket ? `contact frame unavailable (departure bracket ${bracket.join('–')})` : 'contact frame unavailable';
}

function markerDiscontinuity(frame?: ClubheadFrame) {
  if (frame?.marker_assignment_reason === 'conflicting_continuity')
    return ` Frame ${frame.index}: nearby independent marker matches disagree, so the orientation was withheld.`;
  if (frame?.candidate_policy === 'club_profile_geometric_reacquisition')
    return ` Frame ${frame.index}: markers found again as a separate observation, not continuous tracking.`;
  return '';
}

function markerSummary(shot: RealShotSummary) {
  const local = shot.local_clubhead;
  if (!local || !shot.departure_bracket_indexes) return null;
  if (local.anchor_index == null) {
    return local.club ? <p>Club profile {local.club}: no unambiguous marker pose near departure.</p> : null;
  }
  const [before, after] = shot.departure_bracket_indexes;
  const count = local.marker_count ?? 4;
  const stable = local.frames.find((frame) => frame.index === before);
  const motion = local.frames.find((frame) => frame.index === after);
  const confirmation = local.frames.find((frame) => frame.index === shot.departure_confirmed_index);
  const describePose = (frame: ClubheadFrame | undefined) => {
    if (frame?.angle_relative_to_anchor_deg == null) return '';
    const weak = frame.marker_evidence?.filter((item) => item === 'weak_observed').length ?? 0;
    const quality = weak ? ` (${weak} weak)` : '';
    return ` Frame ${frame.index}: ${frame.observed.filter(Boolean).length}/${count} observed${quality}, ${frame.angle_relative_to_anchor_deg.toFixed(1)}° relative to anchor in the image plane.`;
  };
  const estimate = stable?.status === 'matched_partial' ? stable : null;
  const stableDiscontinuity = markerDiscontinuity(stable);
  const motionDiscontinuity = markerDiscontinuity(motion);
  return (
    <p>
      {local.club ? `Club profile: ${local.club}. ` : ''}Local marker anchor: frame {local.anchor_index}.
      {local.club_calibration_candidate && ' Calibration candidate attached; not validated for physical impact.'}
      {estimate &&
        ` Last stable ball frame ${before}: ${estimate.observed.filter(Boolean).length}/${count} observed markers, image-plane estimate only.`}
      {stableDiscontinuity}
      {motionDiscontinuity ||
        (motion?.image_plane_center_px == null
          ? ` No reliable clubhead orientation in frame ${after}.`
          : describePose(motion))}
      {confirmation?.index !== motion?.index && (markerDiscontinuity(confirmation) || describePose(confirmation))}
      {(stableDiscontinuity || motionDiscontinuity) &&
        !shot.contact_pose_2d?.estimate &&
        ' The club pose was not interpolated across this departure interval.'}
    </p>
  );
}

export function RealShotTrackingSummary({ report }: { report: RealShotReport }) {
  return (
    <section aria-label="Image-plane shot tracking">
      <h3 style={{ margin: '0 0 var(--space-sm)' }}>Repeated shot tracking</h3>
      <p style={caption}>
        Image plane only · Not millimetres unless an explicit face model was supplied · Not a physical measurement.
        Fractional frame estimates describe image displacement, not a sensor timestamp.
      </p>
      {report.luma_frame_counts && (
        <p>
          {report.luma_frame_counts.unique} distinct luminance images of {report.luma_frame_counts.reviewed} reviewed.{' '}
          {report.luma_frame_counts.repeated} identical images did not provide new evidence.{' '}
          {report.luma_frame_counts.distinct_payloads_with_repeated_luma} had different payload bytes despite repeated
          luminance.
        </p>
      )}
      {report.shots.length === 0 && <p>No confirmed ball departure in this recording.</p>}
      {report.shots.map((shot) => (
        <article key={shot.shot_number}>
          <p>
            Shot {shot.shot_number} · {contactLabel(shot)} · {shot.coordinate_status.replaceAll('_', ' ')}
            {shot.face_u != null &&
              shot.face_v != null &&
              ` · u ${shot.face_u.toFixed(2)} · v ${shot.face_v.toFixed(2)}`}
          </p>
          {markerSummary(shot)}
          {shot.contact_pose_2d?.withheld_reason === 'nonconsecutive_native_deliveries' && (
            <p>The camera delivery sequence does not establish adjacent images. No contact pose was interpolated.</p>
          )}
          {shot.contact_pose_2d?.estimate && (
            <p>
              Estimated clubhead pose within the departure interval: center{' '}
              {shot.contact_pose_2d.estimate.center_px.map((value) => value.toFixed(1)).join(', ')} px ·{' '}
              {shot.contact_pose_2d.estimate.angle_relative_to_anchor_deg.toFixed(1)}° relative to the image reference.
              Interpolated from image evidence; not the measured pose at contact.
            </p>
          )}
          {diagram(shot)}
          {shot.x_mm != null && shot.y_mm != null && (
            <p>
              Explicit face model {shot.x_mm.toFixed(1)} mm, {shot.y_mm.toFixed(1)} mm · not physically validated
            </p>
          )}
        </article>
      ))}
    </section>
  );
}
