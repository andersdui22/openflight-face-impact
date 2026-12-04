# Calibrated image evidence for Face Impact

The review accepts the `openflight-contact-evidence-v1` JSON recording
binding (recording ID, adjacent departure indexes and their original SHA-256
values). Open the corresponding archived recording and choose **Review
calibrated contact evidence** in Continuous Recording and Frame Replay.

- Required common inputs: `calibration_id`, `pose_evidence`, `ball_evidence`,
  `face` (explicit measured model), `outline_xy_mm` in ordered perimeter
  coordinates about the true face center, measured `ball_radius_mm`,
  `max_spread_mm` and `tangency_tolerance_mm`. Coordinate axes: X toward the
  toe, Y toward the crown, Z pointing toward the ball.
- You may supply externally calibrated `hypotheses` (camera-from-face rigid
  pose plus ball XYZ per hypothesis), or `bound_image_evidence` to derive them
  from the two fixed endpoints. Do not mix the input kinds.
- In `bound_image_evidence`, supply `optics_candidate` for exactly the recording
  device and mode, a `measured_marker_xyz_mm` mapping keyed by marker ID, and
  `marker_binding_source`. Supply `endpoints` in bracket order. Each endpoint
  has `index`, `markers` rows with `id`, `xy_px`, and `status: "observed"`,
  plus at least eight independent `silhouette_rim_px` samples and
  `ball_pixel_evidence: "observed_silhouette_rim"`. Do not substitute estimates,
  low-confidence dots, or an IR-highlight blob for these physical observations.
- Supply at least three distinct `phase_hypotheses` in [0,1] and explicitly
  document their basis in `phase_model_evidence`. The first is nominal. Rotation
  interpolates along the shortest supported path, center and translation
  linearly. This is a phase model, not an exposure or contact timestamp.
- The solver uses IPPE for measured planar markers and guarded nonplanar PnP
  for usable curved-face geometry. It can abstain if fewer than four IDs can
  be bound at either endpoint, if pose ambiguity persists or the silhouette is
  inadequate, or if plausible phase alternatives do not all satisfy tangency,
  surface bounds and uncertainty.
- The output is a model-based estimate and an envelope over supplied scenarios.
  It is not labelled physically validated. The review does not yet extract a
  qualified optical silhouette or a measured physical marker binding
  automatically from ordinary IR clips; no supplied real development clip
  provides the required physical observations.
