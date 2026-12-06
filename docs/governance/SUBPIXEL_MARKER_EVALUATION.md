# Subpixel localization experiment for Face Impact

The production detector already reports fractional contour centroids (and
intensity-weighted component centres on certain fallback paths). This
alternative fits a local spot shape from **original luminance** around an
existing detection. It does not associate identities, recover missing dots
or provide independent physical truth. No live result or existing threshold
depends on this experiment.

The fit rejects near-clipped windows, poor contrast, broad or eccentric
spots, competing shapes and estimates which move away from the original
candidate. Supported input is an isolated compact intensity lobe, not a
general club reflection or an interpolated camera exposure. Its bounds are
protective properties of an experimental model, not admission criteria for
calibrated measurements.

Run synthetic regression and known-geometry validation:

```sh
uv run --extra camera pytest -q tests/test_subpixel_marker.py \
    tests/test_real_shot_live_metric.py tests/test_real_shot_pose_3d.py
```

Compare actual detector centroids and experimental fitted candidates on
selected, original, unpadded NV12 frames from an authorized development clip:

```sh
uv run --extra camera python scripts/compare-marker-localization.py \
    /path/to/authorized-development.zip 10 11 12
```

The comparator checks original payload hashes and returns one record per
baseline strong detection. A null fit is expected when the raw support is
inadequate. JSON Lines records contain detector observations and proposals
in separate fields; use only with permission and do not publish output for
owner clips. With no independent measured centres, real clips establish
coverage and failure modes, not improved positional accuracy.

The known synthetic geometry test uses the real contour-centroid detector,
the same five physical correspondences on both sides, the unchanged
calibrated pose solver and separate held-out points. This verifies a
software advantage on a compact synthetic lobe only. To evaluate clipped
lobes next, keep censoring explicit and require independent two-sided
edge evidence; do not treat saturation as ground truth or force a fit.

The separate censored-core variant fits only unsaturated wings. Two
interleaved groups must independently fit and predict one another, the
wings must cover all quadrants, and bright and dark omitted pixels must
agree with the shape. It can recover a synthetic spot with a saturated
core but refuses asymmetric occlusion, elongated spots and unsupported
plateaus. The comparison runs both variants; production still uses neither.
