import type { MetricPoint, MetricShot } from '../utils/realShotMetricHistory';
import { RealShotImpactDiagram } from './RealShotImpactDiagram';
import { FaceImpactFitDiagnostics } from './FaceImpactFitDiagnostics';

export type LiveImpact = {
  status: string;
  physically_validated: boolean;
  sensor_contact_time_known: boolean;
  outline_xy_mm: MetricPoint[];
  impact: MetricShot['impact'] & { radial_bounds_mm?: MetricPoint };
  departure_bracket_indexes?: number[];
  fit_diagnostics?: unknown;
};

export function RealShotLiveImpact({ result, enhanced = false }: { result: LiveImpact; enhanced?: boolean }) {
  if (
    result.status !== 'calibrated_input_estimate' ||
    result.physically_validated !== false ||
    result.sensor_contact_time_known !== false ||
    !result.impact ||
    !Number.isFinite(result.impact.x_mm) ||
    !Number.isFinite(result.impact.y_mm) ||
    !Number.isFinite(result.impact.radial_mm) ||
    result.impact.radial_mm < 0
  )
    return null;
  const { x_mm: x, y_mm: y, radial_mm: radial } = result.impact;
  return (
    <div aria-label="Conditional live Face Impact">
      <p>Saved conditional estimate; not physically validated.</p>
      {enhanced && (
        <dl className="impact-live-training__offsets">
          <div>
            <dt>{x > 0 ? 'Toward toe' : x < 0 ? 'Toward heel' : 'Horizontal'}</dt>
            <dd>{Math.abs(x).toFixed(1)} mm</dd>
          </div>
          <div>
            <dt>{y > 0 ? 'Above center' : y < 0 ? 'Below center' : 'Vertical'}</dt>
            <dd>{Math.abs(y).toFixed(1)} mm</dd>
          </div>
          <div>
            <dt>From center</dt>
            <dd>{radial.toFixed(1)} mm</dd>
          </div>
        </dl>
      )}
      <RealShotImpactDiagram outline={result.outline_xy_mm} impact={result.impact} renderedFace={enhanced} />
      {enhanced ? (
        <p>Geometry from calibration; box shows software sensitivity. Offset is projected into the face coordinates.</p>
      ) : (
        <p>
          Toe / crown offset: {result.impact.x_mm.toFixed(1)} / {result.impact.y_mm.toFixed(1)} mm. Box: software
          sensitivity range.
        </p>
      )}
      {!enhanced && (
        <FaceImpactFitDiagnostics value={result.fit_diagnostics} frames={result.departure_bracket_indexes} />
      )}
    </div>
  );
}
