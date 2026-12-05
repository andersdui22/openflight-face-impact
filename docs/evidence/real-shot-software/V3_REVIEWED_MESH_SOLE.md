# Optional measured club sole from a registered mesh

This backend review maps a deliberately selected sole patch into the
existing measured face-local coordinate frame. It requires the exact
source mesh and its separately reviewed scale and landmark registration,
then compares the declared measurement frame. Visual geometry alone
does not qualify and an identified physical sole still needs review.

The patch references actual original triangle indices. It preserves all
selected source vertices and applies scale only through the existing
registration. Shared coincident render-seam vertices are treated as the
same exact points; an arbitrary disconnected patch is declined. The
workflow neither infers the full contact-capable underside nor creates
vertices or promises accuracy. It does not change rendering, profiles,
Face Impact, tracking or live camera operation.

The generated OBJ fixture and known registration reconcile source and
metric geometry, and the original ground solver produces the expected
separate modeled first crossing and sampled low point. Negative cases
cover unconfirmed sole regions, unregistered assets, different sources,
wrong face coordinate frames and disconnected regions. No scanner,
hardware test, or physically validated model is claimed.
