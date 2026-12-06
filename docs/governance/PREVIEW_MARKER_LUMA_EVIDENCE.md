# Per-candidate raw luminance in the existing preview

The multi-frame quality review already distinguishes a repeated round
candidate from independently corroborated optical rim evidence. A separate
whole-frame near-ceiling warning can miss bright, very small reflector
candidates. On each distinct reviewed raw luma image, report how many
existing candidate components have a peak code at or above 250.

A peak code above the diagnostic level does not measure the driver's actual
clipping point. It also does not establish that the object is a club marker,
a useful centroid, or a marker identity. Zero near-ceiling candidate counts
do not establish good exposure. When component extraction is unavailable,
its count remains unavailable; fewer than three distinct raw images still
give no sequence evidence.

No recording, preview controls, filters, threshold suggestions, optical
rim gates, or live Face Impact results are changed. This evidence can be
considered alongside existing marker contrast and the optical ball rim
precheck on the same review. Use independently verified originals before
making any physical claim.

```sh
uv run --extra camera pytest -q tests/test_camera_preview_temporal.py \
    tests/test_camera_preview_quality.py
```
