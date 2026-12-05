# Ground reference review (software-only; not part of the live workflow)

The standalone `review_ground_reference` entry point accepts measured
millimetre landmarks already expressed in one calibrated metric frame. A
minimum of three well-spread fit fiducial points define a least-squares plane;
a separately identified, spatially spread hold-out group is not used to fit.
Every point in both groups must agree within the stated geometric error budget.
Distinct IDs and coordinates help prevent exact reuse, but the caller must
actually establish independence, common-frame provenance and the validity of
the supplied measurements. This helper cannot certify any of those.

The known outward hint is independent of the ball and fixes the sign of the
normal. The ball's center must lie demonstrably above the plane; no assumption
is made that a ball on a tee touches the plane. Two surface landmarks define a
forward target direction. The coordinate system is right-handed: +X forward,
+Z outward and +Y = +Z × +X; the origin is the address ball projected to the
plane. The returned `GroundReference` uses the common metric frame, suitable
for the existing ground/low-point math if the sole/poses independently share
that frame. Residuals are diagnostics, not uncertainty intervals. No contact
event, sensor timing, physical calibration, automatic camera guidance, or new
hardware requirement is established.

The fixture uses a translated tilted plane, a 22 mm address-ball height, and
known held-out residuals. Negative tests cover altered held-out points, exact
reuse, degeneracy in either group, incompatible evidence and unresolved
direction. This is separate from the V3.1 Windows build.
