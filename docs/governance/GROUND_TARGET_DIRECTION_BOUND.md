# Conditional target-line angular bound

The existing metric ground review optionally accepts independent bounds for
the two named target endpoints and the fitted plane normal. These must be
for the exact ordered landmarks and common measured coordinate frame, and
must have separate evidence identifiers from the plane fit and held-out
plane check. The function checks associations and units, not whether the
caller actually obtained independent physical evidence. If no bounds are
provided, no angular result is emitted.

Let d be the measured endpoint displacement and let P be its projection
onto the nominal ground plane. The difference between the true and nominal
projectors has spectral norm no greater than sin of the supplied angle
between their normals. Projection cannot amplify the displacement error
from either endpoint. A conservative radius for the vector error is
therefore the sum of both endpoint distance bounds plus
`sin(normal_error_deg) × length(d)` (sine is evaluated in radians).
If that radius reaches `length(P)`, the uncertainty set can reach zero:
the direction is unresolved. Otherwise the angular aperture is
`asin(radius / length(P))`.

This is a bound on the **target vector** alone under the declared premises.
It does not cover the separate error when projecting a moving club pose onto
an uncertain plane, and it does not turn a ground-plane distance residual
or pixel residual into an angle. No normal Replay route, dashboard, or
physical validation decision uses this review result.

```sh
uv run --extra camera pytest -q tests/test_ground_reference_review.py
```
