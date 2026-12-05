import type { MetricPoint, MetricShot } from '../utils/realShotMetricHistory';
import { RealShotImpactDiagram } from './RealShotImpactDiagram';

export type LiveImpact = {
  status: string;
  physically_validated: boolean;
  sensor_contact_time_known: boolean;
  outline_xy_mm: MetricPoint[];
  impact: MetricShot['impact'];
};

export function RealShotLiveImpact({ result }: { result: LiveImpact }) {
  if (
    result.status !== 'calibrated_input_estimate' ||
    result.physically_validated !== false ||
    result.sensor_contact_time_known !== false ||
    !result.impact ||
    !Number.isFinite(result.impact.x_mm) ||
    !Number.isFinite(result.impact.y_mm)
  )
    return null;
  return (
    <div aria-label="Conditional live Face Impact">
      <p>Saved conditional estimate; not physically validated.</p>
      <RealShotImpactDiagram outline={result.outline_xy_mm} impact={result.impact} />
      <p>
        Toe / crown offset: {result.impact.x_mm.toFixed(1)} / {result.impact.y_mm.toFixed(1)} mm. Box: software
        sensitivity range.
      </p>
    </div>
  );
}
