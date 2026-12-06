# Checkerboard registration to a physical face datum

The guided board-marker fit returns XYZ from a checkerboard coordinate system.
The board is not the striking face and its zero is not the clubface center.
This review-only backend primitive requires explicit centre, toe, crown and
outward evidence in the same rigid-assembly coordinate frame. It checks a
separately measured scale span and refuses to silently rescale the fitted
camera/board coordinates. The surface fit, held-out samples and perimeter
must be separate. A right-handed club retains a proper rotation while
outputs to anatomical coordinates preserve toe-positive X.

The existing Studio plane and two-radius surface maths are reused. The result
keeps the independently selected outline, origin, scale-check residual,
surface residuals, and marker coordinates associated with the existing
reference order. Changes to the saved club/camera/optics make the attached
marker candidate stale. This is not a camera measurement of the perimeter or
centre, proof of a sweet spot, an automatically registered live profile, or
an assertion of impact precision. The board and face may be tilted or
offset relative to each other; the software cannot infer a missing face
datum from just reflective dots. The next step is to collect the datum
landmarks from independently observed images or a measured fixture.

The recording landmark review is an internal bridge for a future point-picking
dialog: it turns confirmed, consistently labelled pixel picks with original
frame hashes and distinct fit/check splits into board-space XYZ candidates.
It verifies the image provenance and pose/parallax/reprojection checks, but
does not identify the centre, toe, or perimeter by itself. A displayed pixel
cannot be used when the physical landmark is ambiguous or occluded.

For a curved face, observable toe/top references lie below the centre
tangent and act as chord directions. They establish anatomical directions,
not tangent slopes. A bounded two-axis tangent and bulge/roll fit therefore
uses the measured centre and only the independent fit surface sample.
The held-out sample and the outline are evaluated after fitting and cannot
bend the axes or radii to make the check pass. Insufficient coverage on both
sides of both axes or unresolved curvature is rejected. This refinement
is not used by any live calibration or impact estimator.
