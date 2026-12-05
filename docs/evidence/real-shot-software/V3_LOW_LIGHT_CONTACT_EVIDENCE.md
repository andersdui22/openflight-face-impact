# Secondary localization and original optical evidence

A single bright region located by the fallback detector may be an IR
reflection, not an optical silhouette. The track is only a search hint.
The prior implementation rejected any fallback-localized endpoint before
checking its original raster, even when the image offered a stable rim.

When either departure endpoint is fallback-localized, the model now needs
a third, distinct original image of the tracked ball at address. The
original address image must match the stationary endpoint position and
pass the same three-threshold raw-rim, contrast, clipping, size and
geometry checks as before. Its reviewed optical radius constrains both
endpoint checks. Both original adjacent endpoints must still pass the
raw-rim and range checks, with at least four bound strong observed dots
at each endpoint and supported approach geometry. The output remains
a conditional estimate; no sensor contact time or physical validation
is asserted. Estimated marker coordinates, threshold-filled contours,
ambiguous ball tracks and the review-only partial arc are not admitted.

The optional address frame index and hash accompany optically reviewed
fallback results, without storing the image, changing the detector or
merging the address and two original endpoint identities. Configured
bright localization still uses the original two-endpoint path.

Synthetic planar and curved scenes reproduce the earlier false abstention
for dim but corroborated raw edges, and exercise the real recording worker
and archive. Duplicate or missing address images, incompatible position,
saturated address imagery, insufficient contrast and ambiguous endpoint
localization continue to withhold. These developer tests are not evidence
of contact-measurement precision with real hardware.
