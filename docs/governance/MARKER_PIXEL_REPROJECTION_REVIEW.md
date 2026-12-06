# Optional multiview marker reprojection refinement

The existing automatic geometry path estimates each marker in the calibrated
checkerboard frame from three or more independent fit rays. Its initial
point minimizes squared distances to the rays in world units. A fixed pixel
error can correspond to very different world displacements when view depths
differ. The development entry point can explicitly compare refinement in
the observed image coordinates, using an independent local shift budget.

The board poses are computed before refinement and stay fixed. Only each
marker and its admitted fit observations participate in minimizing summed
squared calibrated pixel residuals. The camera distortion model is applied.
There is no selection of views, removal of difficult points, or estimation
of board scale. The positive shift limit is an experiment constraint, not
evidence of absolute accuracy. The box cannot cross a fit camera plane;
a nonconvergent or bound-limited result, a Euclidean shift beyond the declared
budget, or an inferior fit objective is withheld. The existing per-marker
fit and held-out maximum-error gates remain; even the initial ray estimate
must meet the existing fit gate. Held-out marker pixels are used only once
the resulting point is fixed and cannot select a fallback. Normal recorded
calibration and saved results still use the existing default.

A fixed synthetic evaluation used 24 generated observation sets with five
known marker positions per set and exact boards at different viewpoints.
Pixel noise was Gaussian at 0.13 px per coordinate on fit markers. With
identical 0.8 px validation thresholds for both methods, the median synthetic
position error went from 0.241 to 0.150 mm and RMS from 0.317 to 0.233 mm.
31 of 120 individual points nevertheless moved farther from the known
geometry: smaller image residuals do not guarantee smaller physical error.
This is not a measurement of the ELP or of a club. Board pose uncertainty,
bias, incorrect physical IDs, face coordinates, and physical bounds remain
separate. No software result marks the club ready for physical impact.

```sh
uv run --extra camera pytest -q tests/test_real_shot_multiview_calibration.py
```
