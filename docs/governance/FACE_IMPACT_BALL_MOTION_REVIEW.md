# Face Impact: held ball versus endpoint chord

The pre-departure and outgoing frames provide two separate observable
silhouettes. Existing Live Training interpolates both fitted sphere centers
between those frames, together with the club's pose. This is a geometric
hypothesis, not a sensor-time estimate. It can attribute part of the outgoing
motion to the pre-contact ball. For a known planar virtual first contact at
face X=0, switching only the after-frame ball center 6 mm laterally moved that
model's contact estimate to X=3 mm (phase scenario range 2.5–3.5 mm).

`review_contact_ball_motion` compares the existing chord against holding the
last observed stationary ball center while solving the club approach through
first tangency. The second observation still contains the outgoing ball;
its location is not stated to equal the stationary center. Both models run
the same pose interpolation, geometry (including bulge and roll), tangency
band, face-outline and phase-spread checks. Model disagreement is explicit;
overlapping marginal ranges likewise do not prove accuracy. The review does
not select a model, provide a fallback, modify persisted results, or change
the acquisition, marker, rim or native delivery requirements. Both endpoints
must already have passed qualification; this geometry helper does not qualify
original images or prove that the ball was stationary.

## What the optional bound means

Let c be the stationary center in the first club frame, R the ball radius,
and v the translation of a planar face whose orientation stays fixed in the
chosen interpolation. The intersection phase is (c_z − R) / v_z, and the
contact's face XY is c_xy − v_xy times this phase. A perturbation e in center
position changes contact XY by e_xy − (v_xy/v_z) e_z. Given an externally
justified spherical XYZ error bound E, each coordinate error is bounded by
E times the norm of the corresponding row of this linear map. The joint XY
error is bounded by E times sqrt(1 + (v_x/v_z)^2 + (v_y/v_z)^2). This bound is
about ball-center error only, not a confidence interval. There is no estimate
from a silhouette fit residual, and no substitute zero when the bound is absent.

The analytic result is withheld if the face rotates, is curved, can leave the
measured outline or cannot retain the existing positive-to-negative gap
margins. The phase ranges from the existing solver and the separately bounded
stationary center error are intentionally not merged or promoted to measured
precision. Club pose, radius, lens, trajectory model, deformation, and sensor
timing uncertainty are not covered. The curved comparison is still computed
using the existing surface model, with no claimed analytic uncertainty bound.

Synthetic tests include known offset contact for a curved surface, handedness,
outgoing lateral motion, failed crossing, an edge-of-face uncertainty case,
fixed-seed center perturbations and rendering from camera-space geometry into
luminance images for the actual optical rim and bound pose solver. None is a
physical validation or evidence that unsupported original recordings can
produce millimetre results.

```sh
uv run --extra camera pytest -q tests/test_contact_ball_motion_review.py \
    tests/test_real_shot_live_metric.py tests/test_real_shot_contact_geometry.py
```
