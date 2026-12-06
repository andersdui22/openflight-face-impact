# Face Impact calibration: anatomical axes and reference review

## Optical and physical frames

OpenCV's camera axes are image-right, image-down and forward. Input values in
the club form are anatomical: X toward the toe, Y toward the top, and Z
outward from the face. The camera looking at the front of a right-handed club
sees its toe to image-left. The cross product of toe and top then points into
the face. On a left-handed club it points out. Angle or tilt of the same visible
face does not change this parity.

The rigid solver keeps a proper SO(3) rotation. An explicit right-handed club
maps its anatomical X to negative solver X; Y and Z stay unchanged. A left-handed
club and a legacy, unspecified profile keep their existing coordinates. The
conversion is applied to measured landmarks and outline before pose/contact
calculation; signed impact X and its interval are converted back to anatomical
values. Physical depth, camera-space point and radial distance are not mirrored.
Handedness is part of the existing profile revision, not a graphics setting.
Old profiles and old recordings are not silently reinterpreted.

Ground Replay uses the same boundary for both the landmarks and the sole
geometry supplied in that same measured face frame. Reflecting only the dots
would move an asymmetric sole to the wrong side of the fitted pose. Ground
camera positions, the calibrated plane and target line are not reflected.
The replay result remains conditional modeled geometry, not observed contact.
Studio registration can explicitly receive toe/top/outward anatomical inputs.
The reported mesh transform remains a proper rotation into the solver frame;
its registered sole points are mapped back to the declared anatomical frame
before export to Ground Replay. Generic proper-frame registrations remain
available but cannot implicitly substitute an anatomical right-club sole.

A synthetic reference with known camera optics and physical correspondence
reproduced the reported reprojection rejection for both planar and curved
geometry. With the explicit convention, the front-facing pose survives and
fits the same pixels. Limits remain 1.5 px RMS and 0.1 px candidate-pose margin;
outward-normal, depth and ambiguous-pose checks remain enforced. This is a
verified software defect, not proof it caused every physical calibration failure.
An optics RMS of 0.13 px does not validate the club measurements or a millimetre
result.

## New reference or changed marker order

A reference edit retains mode-bound camera optics and measured club/ball
values, but invalidates the association between physical IDs and old image
slots when the ordered coordinates actually change. Formatting-only edits
do not invalidate it. A saved, unbound measurement is not a live setup.

For a new reference, **Suggest marker identities** enumerates the 4! or 5!
possible orderings of the measured dots. It compares calibrated, outward
poses in original raster pixels, rejects ambiguous poses, limits the winner
to 1 px RMS and requires 0.35 px separation from a credible rival.
The operator still checks the candidate labels and saves explicitly. A
symmetric arrangement can remain ambiguous. The suggestion does not measure
new geometry or turn estimated dots into observations. It runs only in the
calibration setup, not on live frames.

## Next stages and physical limits

1. Reuse guided checkerboard capture and the mono multi-view landmark solver.
   The club and board must have a fixed, known relative transform throughout
   the fitting and independent views. An iPad display must have physically
   checked square pitch at the locked display scale. Neither the screen glass
   nor an arbitrary club placement establishes coplanarity. Board-space marker
   XYZ does not identify a face datum, sweet spot or bulge and roll.
2. Keep the overhead camera optional and separately owned. Probe native
   advertised modes and store optics for each mode and device. Compare
   1080p30 static detail with 720p60 only using measured footprint, blur
   and software/USB cost. Keep the ELP as the primary live source and allow
   training if the overhead camera is missing or busy.
3. Before any joint metric reconstruction, verify overlapping calibrated
   geometry, parallax and independent board points. Before dynamic fusion,
   measure offset, latency, drift and rolling-shutter effects with a common
   physical timing event. Host callback and driver intervals are not
   synchronized exposures; an interpolated view is not an observation.
4. Benchmark robust bundle adjustment, alternate PnP methods and temporal
   models against the existing solver on known scenes and held-out physical
   observations before adopting them. Compare bias, ambiguity, gaps, runtime
   and abstention, not only in-sample reprojection RMS. Keep 1–2 mm as an
   ambition, not an accepted accuracy claim.

These changes do not open a second camera, produce a 3D face from photos, or
validate a physical strike. They also do not alter the previous shot
registration, archive format, or benchmark harness.
