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

## Separately qualified partial rim in saved Replay

The comparison above still requires a closed rim. The separate partial-rim
sampler now also compares interpolated visible edges **after** it accepts its
unchanged original-pixel evidence. The obstruction still needs independent
confirmation, and the same visible coverage, original sample support, clipping
and shape tests still apply. For each accepted source ray, keep its original
inside pixel and the immediately adjacent outside pixel. Interpolate the
original luminance crossing of the requested middle level only between these
two positions. A weak crossing or a comparison fit which no longer meets the
existing arc/shape requirements withholds the entire refinement, not the
original qualified evidence. Planar depth review cannot interpolate through
the independently observed foreground. No hidden section is filled.

On a fixed generated edge profile with 36 combinations of fractional center
and radius, the median absolute radius difference to the generated circle
was 0.48 px for the bright-side pixels and 0.001 px for the interpolated
variant, rounded. This is a deliberately ideal linear luminance model, not a
claim of optical resolution, physical ball range precision or accuracy on a
golf shot. A separate generated 42.70 mm sphere case exercises the calibrated
cone solver on both sets of positions. The saved review draws a separate cyan
overlay and never passes interpolated positions as observed pixels, copies
them into the contact review, or changes the live metric acceptance policy.

### Curved wood and driver geometry

When independent evidence includes a previously prepared curved face and
sphere pose, depth ordering checks the measured bulge/roll sag, not the
tangent plane at face center. Along each calibrated ray the solver brackets
the root within a conservative sag slab and the inset measured face outline.
It refuses intervals that do not establish a unique front-facing crossing
and treats near-equal depths as unresolved at the supplied margin.

This is conditional evidence: it must intersect separately observed
foreground pixels before affecting partial-rim review. It does not derive
an occlusion mask from shape alone, assign ball identity, or replace a missing
optical contour in live or saved metrics. Missing or unusable curvature
withholds the curved comparison rather than silently substituting a plane.

### Native last-stationary frame review

The native comparison now binds the last stationary candidate to its exact
saved luminance hash and consecutive native delivery. It checks three earlier
address originals and independently fits a sphere from each one, requiring
agreement within a caller-supplied diagnostic limit. Neither departure
endpoint contributes to that prior. The target still requires its own
observed tracker localization, at least four strong, bound marker positions,
and separately identified foreground pixels. Optical levels come from the
shared acceptable address contrast, not from making the target pass.

A requested mask for the first moving frame is rejected. Native delivery
order is not sensor exposure timing. This is a conditional review primitive,
not a new live acceptance path, replacement moving-ball position, or
an automatically saved physical result.

In the desktop Replay page, an eligible retained native shot and its exact
saved club calibration expose **Review visible ball edge with saved
calibration**. Load the last stationary original, draw a rectangle over
independently visible foreground, and confirm the annotation. Replay
reconstructs the saved bracket with the original detection settings, requires
the same confirmed departure, and displays the conditional comparison.
A different club, calibration revision, recording, target hash, missing
native receipt, unreadable frames or failed bracket comparison withhold it.
Imported clips and calibration captures do not use this route. The operation
does not write the recording, change the existing shot or save a metric.

**Suggest a foreground box** is optional. It requires a compact connected
luminance change relative to all three independent, locally stable address
images. The component must cross the expected ball rim and extend into
the surrounding original image; enough of its actual changed inner pixels
must agree with the separately prepared planar or curved depth model.
Darkness inside the ball image alone, a broadly changed exposure window,
two competing regions or incompatible depth withhold the suggestion.
The result is an editable rectangle, not an observed occlusion; the user
must independently confirm visible foreground before any optical review.

### Independent third-pose sensitivity (development comparison)

An original observation immediately before the existing departure bracket
can constrain a second pose path. Translation and local rotation-vector
coordinates are interpolated quadratically at order phases −1, 0 and 1.
The original endpoint ball path is held fixed and both pose paths use the
same contact, outline and phase-sensitivity gates. The three-pose result is
reported separately from the original bracket result; it is not an accuracy
bound or a preferred measurement. Native delivery must be consecutive and
the third raw luminance image and bound marker observations independent.
A missing or reacquired pose cannot fill the third observation. The phase
coordinates are interpolation parameters, not sensor exposure times.

The desktop's saved-calibration review includes **Compare two and three
observed club poses** for eligible native automatic clips. It repeats the
recorded bracket with the original detection settings, requires the unchanged
saved calibration and exact original frame receipts, and asks for no
foreground annotation. It states the conditional difference only when both
estimates pass the same gates; otherwise it describes which model was
withheld. Nothing is written to recording, training history or Live.
