# Combine reviewed ground, address ball, sole and original strike poses

The offline backend can now combine the stationary optical ball candidate
and its separate board plane, a registered optional mesh sole, and
explicitly identified marker observations on verified strike frames.
A common camera pose and marker/sole coordinate frame are confirmed by the
operator. Optics content, ball radius, reviewed club calibration revision,
original reference versus strike payloads and time ordering of frame
indices are checked rather than inferred.

The algorithm continues to distinguish the first modeled intersection
from the lowest sampled geometrical position, and refuses to bridge
missing, weak or ambiguous poses. No results are saved or sent to physical
statistics; there is no sensor timing or approved physical measurement.
The developer workflow still requires independently established physical
geometry for actual use. A finished live UI or automatic ground gate
is not part of this preparation.

One generated replay combines an optical ball from original NV12 frames,
an independently registered source-mesh sole, calibrated marker poses and
a known camera-space plane. It reproduces separate known events while
negative tests reject altered optics, a moved camera, wrong measured
radius, wrong sole coordinate system, reused/future reference images and
a stale club calibration.
