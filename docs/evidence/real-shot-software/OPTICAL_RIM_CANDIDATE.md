# Optical rim candidate from original luminance

Developer evidence based on draft PR #85 at
`851582f06366b9612e86811d105a239e8e513f84`. No acquired images, private
benchmarks, real camera or physical precision are involved. This helper is
not called by live capture or the metric solver.

The current automatic detector and existing bright-contour extractor can
return a component of the ball highlight, not necessarily the optical
silhouette. The calibrated contact solver requires independently observed,
frame-bound rim samples: on both distinct departure endpoints, measured
camera optics and physical marker identities must also match. A physically
correct-looking circle fitted to a glare spot does not satisfy that contract.

## Conservative review candidate

Given an independently proposed in-image ROI and radius interval, three
explicit luminance levels and a clipping code appropriate to that raster mode,
the helper reuses the existing bright-contour extractor without modifying its
thresholds or algorithms. All three levels must isolate one closed component;
the fitted ellipses must be plausible and agree. A broad clipped plateau,
cropped boundary, unstable threshold response, likely partial occlusion or an
intersection with the optional known occlusion mask all prevent a proposal.
Rejection is conservative: well-shaped balls with saturated interiors can
also be rejected; dark balls and partial arcs are intentionally out of scope.

The candidate contains actual integer raster boundary samples at the middle
level, not filled-in arcs or samples projected by the fitted ellipse. The
fit is only a diagnostic and may be biased by quantization, palette clipping,
blur or the threshold chosen. It does not establish subpixel rim accuracy,
ball identity, range or physical timing. Diameter cannot distinguish a
pixel-identical, unsaturated circular reflection when looked at in isolation.

Every possible success has `candidate_requires_optical_review` status and
cannot on its own satisfy the solver's `observed_silhouette_rim` evidence label.

## Real endpoint path

1. Use controlled, clear grayscale optics and registered departure endpoints.
   Use independent scene/ball placement for the coarse radius/ROI prior, and
   proof of ball identity rather than a stronger assumed threshold.
2. Display against original pixels with any club/dot occlusions. Verify both
   endpoints separately. Keep confidence or acceptance separate from position
   and record optical identity and clipping/blur diagnostics.
3. Bind corroborated coordinates, endpoint indexes and raw hashes; estimate
   measurement spread including radial/edge uncertainty, and provide measured
   optics, measured ball radius, surveyed marker-to-face mapping and plausible
   phase hypotheses to the existing solver. If source identity, topology or
   visibility is ambiguous, keep the measurement withheld.
4. Establish real recall, false positives and measurement uncertainty on
   separately authorized physical runs. Do not treat percentage thresholds or
   synthetic results in this helper as fit tolerances for the ELP camera.

```bash
uv run --extra camera pytest -q tests/test_optical_rim_candidate.py \
  tests/test_real_shot_metric_recorded_fixture.py tests/test_real_shot_metric_sensitivity.py
```

## Saved-pair review in the app

Open Face Impact → **Continuous Recording and Frame Replay**. Open a diagnostic
recording and then **Inspect optical rim candidates**. Choose the first frame
of an adjacent pair, select **Load original pair**, then drag a box on each
raw luma image. You can also enter or edit each box using the keyboard as
`X0,Y0,X1,Y1` (original pixels; right and bottom excluded). The two inputs
are updated with the exact coordinates from each drag, and changing the
first frame clears both boxes and the previous results. A selected box is
not evidence of an observed ball. Obtain the coarse projected
radius bounds from a separate setup reference; do not use the suspected
bright spot to size its own proposal. Supply the luminance levels and clipping
code for this recording. They are deliberately not inferred from gain,
exposure, or nominal sensor bit depth.

At both ends the route checks the loaded mode, adjacency, distinct indexed
SHA-256 values and actual saved payload bytes before running the proposal.
The browser displays the two original luma images, selected boxes and returned
samples. A rejected endpoint produces no drawn samples, and the pair stays
withheld. The displayed pair does not establish a measured contact bracket,
save a metric row or change the original recording. The separate calibrated
review still requires corroborated observed evidence.

![Synthetic saved-pair diagnostic view with graphically selected boxes](optical-rim-selection.jpg)

Route and algorithm regression tests:
`uv run --extra camera pytest -q tests/test_recorded_rim_review.py tests/test_optical_rim_candidate.py`.
App browser fixture: `cd ui && npx playwright test optical-rim-review.spec.ts`.
