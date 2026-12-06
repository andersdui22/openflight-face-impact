# Stationary rim review on original delivered address images

The repeatable stationary edge solver can assess whether nearby images
support the tracker’s address-ball hypothesis. Running it on handpicked
frames risks ignoring dropped deliveries or selecting frames after the
ball has begun to move.

The development API `review_native_stationary_address` uses exactly the
three images before the earlier departure endpoint, after the tracker’s
stationary lock. All three ball localizations must agree with the lock.
It rejects missing or repeated originals, a gap in native delivery
sequence, a changed location/radius and missing independent edge support.
The earlier endpoint contributes a receipt only; neither departure
endpoint contributes pixels to the fit. No missing circle arc is filled.
The result preserves frame indexes, delivery sequences and luminance hashes.

This experiment produces a conditional address contour, not ball depth,
contact time or physical Face Impact. It does not update a shot, substitute
a missing departure rim, infer a mask from darkness or alter the production
metric gate. Existing threshold, radius and optical-fit requirements are
unchanged. Generated images cover successful fit, conflicting and missing
evidence, identical local image crops, and independence from the departure
endpoint pixels.
