# Replay: one-pixel contact sensitivity

The guided contact review can optionally re-evaluate an admissible result
with one image-coordinate change at a time. There is no additional work on
ordinary live shots or on an unselected guided review. The calculation
does not edit annotations, calibration, original recordings, the nominal
estimate, its phase range or session history.

For each departure endpoint independently, the tool checks ±1 pixel on
each image axis, either on one observed marker or on the whole optical
ball rim. Both original model gates and contact phase hypotheses remain
the same. Four visible marks at both endpoints mean 32 marker cases;
five at both mean 40. There are eight rim translations. Only one endpoint
is changed in each case. The largest displacement is in the projected
face coordinates and is computed only among supported cases. Cases with
off-image evidence or no model solution are counted as unsupported, not
zero. A nominally withheld shot has no sensitivity report.

This is a deterministic stress indicator, not a physical uncertainty bound
or calibrated error distribution. It does not cover simultaneous changes,
rim radius or blur, a different geometry, or camera/exposure timing errors.

Generated planar and curved recordings exercise the original calibrated
solver. With one deliberately strict planar tolerance, the unchanged
nominal result is supported while all 32 marker perturbations abstain;
the report exposes this fragility instead of giving a zero error. The
curved five-dot browser case deliberately has only four visible in its
second endpoint and tests 36 marker shifts. No physical tests were run.
