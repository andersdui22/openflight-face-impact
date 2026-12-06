# Replay review: effect of ball rim size

Moving an entire optical rim by one pixel tests the ball's image position.
It does not test the effect of getting the sphere's apparent size wrong,
which also affects reconstructed depth.

Opt-in sensitivity review now tries expanding or shrinking the rim by one
pixel in one endpoint at a time around its fitted image ellipse centre.
A degenerate fit, an extrapolated centre outside the observed extent,
out-of-image points or a failed geometry scenario is unsupported rather
than treated as zero error. A supported scenario reruns the same contact
solver. The actual clicked evidence, nominal estimate, recording and
profile are unchanged. Display counts and largest supported estimate shift
separately from movement of the whole rim and marker-position stress.
This is software sensitivity, not physical accuracy or an uncertainty bound.

The separate developer entry point `review_native_rim_size` applies
the same perturbation to already-qualified automatic native endpoints.
It keeps the original marker poses, ball diameter and crossing rules.
Only the sphere fit changes on one frame at a time; a failed nominal
contact, missing raw rim or invalid native delivery is not repaired.
Acquisition, live results and archive behavior stay unchanged.

In generated plane and curved native-contact scenes, the unchanged
solver admitted two of four artificial variants. The largest supported
changes were approximately 2.62 mm and 3.03 mm respectively. The
unsupported cases are important evidence, not error-free outcomes.
These are conditional synthetic sensitivity probes, not measured error.
