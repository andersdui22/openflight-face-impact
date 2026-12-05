# V3 partial optical rim proposals (software evidence)

The review-only sampler takes an independent 2D ball center and size proposal,
the original uint8 luminance raster and an independently known boolean
occlusion mask. Darkness alone does not establish an occlusion. There is no
change to replay, live tracking, automatic capture, threshold configuration,
camera state, calibration or Face Impact results.

At explicit luminance thresholds, the sampler retains original bright-side
edge pixels only. It samples 72 directions around the proposal, leaves a
one-pixel margin around the occluder, rejects competing radial edges and
omits weak, unstable or clipped edges. A proposal needs at least 20 distinct
pixels, stable support on at least 80% of directions outside the mask, no
unexplained gap of four consecutive directions, and at least 210° of
coverage after fitting. A fit inconsistent with the independently supplied
center/radius or a clipped annulus is rejected. Circle fit fields are only
diagnostics; the sampler never supplies interpolated rim samples.

Synthetic cases include an occluded disk with known source-pixel truth,
one-sided arcs, invalid or unrelated masks, image-boundary clipping,
weak/saturated edges, competing rings, inconsistent radius and unexplained
gaps. Run:

```sh
uv run --extra camera pytest -q tests/test_partial_optical_rim_candidate.py tests/test_optical_rim_candidate.py tests/test_recorded_rim_review.py
```

Local developer tests: 31 passed across these three files; targeted Ruff and
diff check passed. The thresholds are conservative software heuristics,
not calibrated OV9281 tolerances. An apparently circular partial contour
does not establish that the object is the ball, locate the ball physically,
or validate recovery on real swings. Do not feed this output into the
metric solver as independently observed rim evidence.

## Saved replay integration

From Replay, open **Inspect optical rim candidates**, load the adjacent raw
frames and mark the usual blue review boxes. For an endpoint with a visibly
identifiable obstruction, expand **Review visible edges around a known
obstruction**, confirm the obstruction, and supply independently established
native-pixel center/radius and original-image occlusion box. The next frame
can still use the unchanged closed-rim check. Amber shows the excluded box;
yellow samples are the returned source pixels, never filled across the box.

The replay adapter checks existing original payload identities and rejects
identical decoded luma just as before. It adds no save/export path for these
candidates, calibration override, source markings, or live behavior. The
route test verifies an actual synthetic occluded frame produces only visible
rim candidates, while unconfirmed and invalid geometry are rejected. The
browser test exercises the existing and optional forms and their overlay.
