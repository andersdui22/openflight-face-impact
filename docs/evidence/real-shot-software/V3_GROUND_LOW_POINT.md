# Ground Impact and Low Point: synthetic geometry foundation

This standalone V3 implementation is **not wired to training, capture, replay
or benchmarks**. It does not derive a plane, a club sole, a ball position or
a pose from camera data. The caller must independently qualify all of these
inputs, bind them to a common metric coordinate frame, and pass unavailable
or unqualified poses as absent. Ordered adjacent frames are required, not
fabricated samples or sensor times.

The plane's supplied outward normal controls the signed distance. Projecting
the target direction onto the plane defines positive downrange. A sole point's
offset from the projected stationary ball center is negative before the ball
and positive after it; a separately supplied comparison band classifies
“at ball”. No geographic orientation or handedness is assumed.

**Ground Impact**: transform each indexed sole vertex into the common frame
at each sample, then find the earliest downward crossing from positive clearance
to the plane, using the chord between positions of that same vertex. The
result records frame indexes and a dimensionless interpolation fraction, not a
timestamp. A prototype 30-degree adjacent rotation guard refuses early
intervals outside this simple model; it is not an empirically validated product
threshold. Simultaneous crossing points at different projected offsets, missing
or discontinuous poses, and an initially touching or submerged sole all preclude
a first-contact claim. No crossing only describes this qualified piecewise-linear
model and window, not actual absence of ground contact.

**Low Point**: take the lowest sampled sole-vertex clearance. Report a position
only if the minimum is uniquely associated with one interior sample and one
longitudinal offset. This is a sampled sole minimum, not a club-center
trajectory fit, an inferred between-frame minimum or the same event as the first
downward crossing. Negative model clearance does not show soil compression or
make footage into a contact observation.

Run: `uv run pytest -q tests/test_ground_impact.py`. Synthetic coverage includes
before/at/after classes, a different sampled low point, tilted plane/frame
equivalence, qualified model-only non-crossing, changing support vertices,
rotation rejection, missing evidence and simultaneous points. Physical accuracy,
independent actual event timing, camera observability and angle of attack were
not tested. Further work needs calibrated observed metric pose and quality
bounds, ground profile and sole geometry, and independent physical ground
contact/low-point references before exposing measured values in training.
