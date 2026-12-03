# Gates 20–21 offline marker tracking

Baseline: PR #62 at `f60985ca4713178310ecbe67353a97d085891a21`.
Authority: Project Law V1 with the approved storage amendment, Master
Development Plan V1.2 at `3ae8769363814e9dc9c8007927c0438ab0f2c811`,
and the owner's 2026-12-03 offline tracking extension.

## Algorithm and limitations

Offline replay reads one checksum-verified native payload at a time. The
existing contour detector keeps distinct connected bright regions, filters
by area and shape, and records the contour centre, binary and intensity
weighted centroids, area, bounds, circularity, elongation, peak luma and
local contrast. The ball mask is diagnostic and may hide a nearby dot.
The separate marker threshold starts at Y100 in the UI. Try Y80 as a
comparison. The API also accepts marker area limits and a weak threshold.
After an unambiguous three-marker fit, a local Y45 search can report a
separate weak candidate near the fourth projected location. This candidate
never enters the accepted correspondence or updates continuity. No
global morphological closing is used.

A bounded orientation-preserving 2D similarity fit tests permutations of
up to four points and subsets when three are available. The fit ranks RMS
residuals and requires separation from the next eligible hypothesis.
Temporal movement gates reject jumps. Underconstrained frames carry only
short-lived estimates, and joined or ambiguous candidates do not force
identity. A duplicate cannot advance state. A delivery discontinuity
invalidates local IDs. Reacquisition after a short gap needs a valid fit.
After longer loss, unreferenced tracks start a fresh local ID generation.
This model assumes local 2D similarity; perspective deformation and strong
rotation out of the image plane can trigger rejection.

Optional labelled reference JSON bundles contain `document` and
`image_base64`. The document requires `schema_version: 1`,
`coordinate_system: "image_pixels_xy"`, `revision`, `provenance`,
`evidence_class` (synthetic or verified_image_reference),
`reference_image_sha256` and `markers`, an object with P1–P4 coordinates
as [x, y] arrays. The SHA pins the exact accompanying reference image
bytes. Export records the document hash and reference revision. The
operator must independently establish correspondence and provenance before
classifying a reference as verified. Bundle validation cannot prove the
physical origin of the asset or convert image coordinates to metric pose.

## Benchmark contract

Score the exported analysis JSON against a separate annotation file:

```sh
uv run --extra camera python -m openflight.camera.marker_tracking_benchmark annotations.json analysis.json
```

Annotations require `schema_version: 1`, `recording_id` matching the report,
`evidence_class` (synthetic or independent_qa) and unique `frames` entries
with `index` and `markers`. Markers contain `position_px: [x, y]` and can
include `verified_id`. An event frame may include `expect` with
duplicate, abstention or reacquisition. Optional top-level
`departure_candidate_interval: [first, last]` scores the estimated interval.
Only annotated frames are scored. A one-to-one assignment scores precision,
recall, false positives and misses at 1, 2 and 3 pixels. The report counts
ID switches, agreement with verified labels and event handling separately.
Keep dataset A for regression and B for held-out stress testing.

## Independent QA evidence and next physical test

Dot reported dataset A (7237cd67) with 1,051 frames, 632 unique, 419 repeats
and ball departure between 408 and 409. Four dots were clear at 407, three
clear and one weak at 408, two clear at 409 and three clear at 410. Dot's
best and next match from 407 to 408 were about 0.027 and 2.47 px RMS.

Dot reported dataset B (cc41e9ee) with 1,048 frames, 724 unique, 324
repeats and ball departure between 550 and 551. Four possible markers at
549 reduced to three at 550. The predicted fourth location near
(394.0, 197.2) had no measurable reflection. Dot reported merged
ball/club reflections at 551–553, all 1,047 sequence deltas equal to +1,
and persistent 16 ms timestamp groups. Neither original nor benchmark
annotations were available for independent reproduction here.

Replay frames 407–410 and 549–553 in Marker Tracking with four expected
markers. Inspect observed versus estimated points and compare Y100 to
Y80 without changing capture settings. Export the compact analysis and
retain the original. The provisional ELP setup remains 640×480 NV12,
nominal 210 FPS, exposure −6, gain 100, IR and 20+20 frames. The −7 and
−8 profiles were reported too dark. These checks do not determine
sensor exposure timing, metric pose, physical contact or Face Impact.
