# Subpixel optical rim comparison

A closed, already-qualified optical contour is a prerequisite. The
development comparison runs the existing full-rim checks first with the same
minimum radius, contrast, circularity, stability across levels and clipping
policy. For a known exclusion it also requires the qualified interior not
to overlap it. It does not repair partial rims.

OpenCV's existing contour uses samples on pixel centers inside the selected
brightness boundary. The algorithm preserves those observed pixels separately
and estimates a middle-level edge position within 1.5 pixels of each center.
It takes half-pixel steps across the outward radial neighborhood using bilinear
interpolation of original uint8 values, then linearly interpolates the level
between two bracketing samples. It refuses to omit a failed original sample:
missing coverage, clipping or a known exclusion in the native stencil, weak
local slope, or ambiguous/nonmonotone edge evidence withholds the refinement.
No interpolation fills an unobserved angular sector.

In a deterministic software fixture over 36 rendered spheres, a 42.70 mm
diameter supported the same calibrated cone fit for both variants. The suite
used three depths (530/820/1080 mm), three raster phases, two contrasts and
two blur settings (none and a 0.6 px Gaussian). Across that particular suite
the depth median absolute error was 21.36 mm at pixel centers and 1.23 mm
using the estimated boundary; worst cases were 45.10 and 4.30 mm. Median
camera-lateral XY error was 1.08 and 0.06 mm respectively. Those are errors
against synthetic source geometry for **ball center**, not clubface impact
accuracy. The renderer does not model actual optics, sensor blur near a club,
IR highlight geometry, or camera-time behavior.

Deliberate missing arcs, strong smear, clipped plateaux, a competing
reflection and inadequate contrast do not become accepted arcs. A clipped
local stencil can also prevent refinement when the full-rim test passes.
This comparison is not used by standard Live Training or Replay. It does
not certify sphere identity, exposure, physical scale, depth, contact point
or measurement uncertainty. In particular it cannot recover detail in an
original frame that did not satisfy the existing optical prerequisites.

```sh
uv run --extra camera pytest -q tests/test_subpixel_optical_rim.py \
    tests/test_real_shot_live_optical.py tests/test_real_shot_pose_3d.py
```
