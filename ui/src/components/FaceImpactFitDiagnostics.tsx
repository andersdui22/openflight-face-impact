type EndpointFit = {
  frame_index: number;
  strong_observed_dots: number;
  pose_method: 'planar_ippe' | 'nonplanar_ap3p_lm';
  pose_rms_px: number;
  optical_rim_samples: number;
  optical_rim_threshold_shift_px: number;
  sphere_max_residual_rad: number;
};

const acceptedMethod = { planar_ippe: 'Planar pose', nonplanar_ap3p_lm: 'Nonplanar pose' };

function endpointFit(value: unknown): value is EndpointFit {
  if (!value || typeof value !== 'object') return false;
  const row = value as EndpointFit;
  return (
    Number.isSafeInteger(row.frame_index) &&
    row.frame_index >= 0 &&
    Number.isInteger(row.strong_observed_dots) &&
    row.strong_observed_dots >= 4 &&
    Object.hasOwn(acceptedMethod, row.pose_method) &&
    Number.isInteger(row.optical_rim_samples) &&
    row.optical_rim_samples > 0 &&
    [row.pose_rms_px, row.optical_rim_threshold_shift_px, row.sphere_max_residual_rad].every(
      (number) => Number.isFinite(number) && number >= 0
    )
  );
}

export function FaceImpactFitDiagnostics({ value, frames }: { value?: unknown; frames?: number[] }) {
  if (
    !value ||
    typeof value !== 'object' ||
    !('schema' in value) ||
    value.schema !== 'openflight-live-face-fit-diagnostics-v1' ||
    !('endpoints' in value) ||
    !Array.isArray(value.endpoints) ||
    value.endpoints.length !== 2 ||
    frames?.length !== 2 ||
    !value.endpoints.every(endpointFit) ||
    value.endpoints[0].frame_index !== frames[0] ||
    value.endpoints[1].frame_index !== frames[1] ||
    frames[1] !== frames[0] + 1
  )
    return null;
  const support = 'address_rim_support_frame_indexes' in value ? value.address_rim_support_frame_indexes : null;
  const reviewedPair =
    Array.isArray(support) &&
    support.length === 2 &&
    support.every((index) => Number.isSafeInteger(index) && index >= 0) &&
    support[1] === support[0] + 1 &&
    support[1] < frames[0]
      ? support
      : null;
  return (
    <details aria-label="Face Impact fit checks">
      <summary>Inspect Face Impact fit checks</summary>
      <p>These are model-fit diagnostics, not impact accuracy or physical validation.</p>
      {reviewedPair && (
        <p>
          Address frames {reviewedPair.join('–')} supported the radius search. They did not replace the two contact
          endpoint contours.
        </p>
      )}
      <dl>
        {value.endpoints.map((row: EndpointFit) => (
          <div key={row.frame_index}>
            <dt>Frame {row.frame_index}</dt>
            <dd>
              {acceptedMethod[row.pose_method]} · {row.strong_observed_dots} observed dots ·{' '}
              {row.pose_rms_px.toFixed(2)} px fit residual
            </dd>
            <dd>
              {row.optical_rim_samples} rim samples · {row.optical_rim_threshold_shift_px.toFixed(2)} px shift across
              thresholds
            </dd>
            <dd>Sphere fit max angular residual: {(row.sphere_max_residual_rad * 1000).toFixed(2)} mrad</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
