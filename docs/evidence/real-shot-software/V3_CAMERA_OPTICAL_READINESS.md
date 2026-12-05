# Camera setup: test a stationary optical ball rim

A round outline in the preview does not show that the native raster
contains a stable optical edge. The user-requested multi-frame quality
check now reports the existing raw-luminance rim check on the separate,
stationary-looking round candidate. It uses the same-sized, distinct
sampled frames and unchanged contrast, boundary and multi-level contour
checks used in live estimation. No filter output becomes tracking data.

The review distinguishes not tested (no stable unique candidate or
insufficient size), tested but unsupported, and supported. It reports
counts of failed checks such as hitting the raster margin. Identical images
are not added as extra observations. It does not infer a moving rim, true
ball identity, exposure timing, camera calibration or physical accuracy.
No driver setting, original frame, profile or estimator is changed.

Synthetic tests compare five sharp centered images with five equally sized
candidates close enough to the frame boundary to fail, and exercise moving,
ambiguous, too-small and duplicate cases. The screenshot demonstrates
the tested-but-unsupported state using a generated browser fixture.
