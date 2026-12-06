# Stationary rim evidence experiment

Allow complementary visibility in several stationary, spatially aligned originals
to corroborate the same optical rim. The reviewer keeps the original source pixel
and original frame position for every supporting ray. It never forms an averaged
image, interpolates pixels or substitutes the address result for an observed
moving contact endpoint. It never converts the result to millimetres.

The caller supplies an independent image-space search proposal and either a
separately established occlusion mask or no mask for each original. A missing edge
is not an occlusion mask. Distinct local luminance is required; change elsewhere
in the image cannot turn a repeated crop into independent evidence of the rim.
At least two consistent original samples support each accepted ray. Competing edges,
unexplained gaps, inadequate angular coverage and inconsistent shape are rejected.
For every source, its supporting pixels are also checked against a fit whose rays
each have at least two other contributing originals. This is a geometric
stability check, not independent evidence that the object is the ball.

```sh
uv run --extra camera pytest -q tests/test_multiframe_optical_rim.py \
    tests/test_partial_optical_rim_candidate.py tests/test_optical_edge_support_review.py
```

The synthetic case uses separate foreground occluders and a known stationary
disk. Negative cases include unknown occlusion, shifted optical edges, identical
local luminance and one-sided coverage. This is an offline experiment; current
live tracker and its optical admission criteria are unchanged.
