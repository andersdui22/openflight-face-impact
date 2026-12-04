import type { CSSProperties } from 'react';

export type RealShotSummary = {
  shot_number: number;
  contact_frame_estimate: number | null;
  departure_bracket_indexes?: [number, number];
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
  shots: RealShotSummary[];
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

export function RealShotTrackingSummary({ report }: { report: RealShotReport }) {
  return (
    <section aria-label="Image-plane shot tracking">
      <h3 style={{ margin: '0 0 var(--space-sm)' }}>Repeated shot tracking</h3>
      <p style={caption}>
        Image plane only · Not millimetres unless an explicit face model was supplied · Not a physical measurement.
        Fractional frame estimates describe image displacement, not a sensor timestamp.
      </p>
      {report.shots.length === 0 && <p>No confirmed ball departure in this recording.</p>}
      {report.shots.map((shot) => (
        <article key={shot.shot_number}>
          <p>
            Shot {shot.shot_number} · {contactLabel(shot)} · {shot.coordinate_status.replaceAll('_', ' ')}
            {shot.face_u != null &&
              shot.face_v != null &&
              ` · u ${shot.face_u.toFixed(2)} · v ${shot.face_v.toFixed(2)}`}
          </p>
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
