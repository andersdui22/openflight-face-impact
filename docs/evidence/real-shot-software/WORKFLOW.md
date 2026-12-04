# OpenFlight software milestone: club setup and calibrated contact review

Draft software continuation, stacked on PR #67 at `5b45286`. No physical
gate is closed. No capture, Media Foundation, launcher, benchmark, scoring,
or reference-data changes. Private owner-authorized recordings are not
stored in GitHub.

## Available in the Windows UI

- In Continuous Recording and Frame Replay, optionally analyze a completed
  recording automatically. This does not trigger a camera recording or
  manufacture a departure. The previous manual analysis is still available.
- Open a dedicated setup recording. Center one stationary club with no ball
  or other bright objects, navigate to a sharp frame, and choose **Detect
  four or five dots** in Club marker profiles. The current frame and two
  neighboring byte-distinct frames must agree. The measured anchor centres
  establish local IDs, distances and angles (the latter are in export data).
  Ambiguous patterns are rejected rather than filled in.
- Name a player or use the session-only Guest bag. Save, rename, delete, or
  redetect an individual club. Previous profiles migrate to the default
  player. Stored profiles are scoped to camera and capture mode. **Recognize
  saved club** uses a clean reference pattern and abstains if profiles are
  close or a five-dot pattern might be missing a dot. It does not silently
  switch clubs during a swing.
- Fit lens intrinsics with the measured checkerboard and held-out views. For
  a planar club reference, capture the same board and then the steady club
  in one setup recording, without moving the camera. Use a jig to put the
  dot centers in the measured board plane, within the board footprint.
  Select both frames and use **Estimate planar marker scale** with the
  compatible optics candidate. It detects the board corners, holds some out
  to check the fit, and exports marker coordinates and pairwise distances
  in the board's metric plane. The board does not establish a face center,
  club axes, physical coplanarity or driver curvature.
- For metric contact review, the optional separate evidence import requires
  original adjacent frame hashes, an explicit calibrated camera-to-face and
  3D ball observation, measured planar or curved surface geometry, measured
  ball radius and multiple supported same-time hypotheses. Cases inconsistent
  with tangency, face bounds or the supplied uncertainty limits withhold the
  result. Accepted candidates can be reviewed as a face plot with offset,
  mean/spread for a shared calibrated group, and an uncertainty envelope.
  This envelope is the range of supplied hypotheses, not a population
  confidence interval. There is no physical validation flag set by this
  software.

## Choice of physical reference

Use the reusable chart, not the apparent diameter of IR dots. Reflections
can saturate, blur or shrink at a threshold; illustrative dot diameter is
not an independently recovered scale, and individual dots may be tilted.
Measured ball diameter can help recover ball range if the calibrated camera
sees enough true silhouette from independent evidence. The IR highlight
alone is not the true rim, and ball scale does not place the club in the same
plane. Use the measured chart for optics and planar scale; use measured
depth or a measured surface/target binding and multiple perspectives for a
curved face. No nominal curvature or depth is silently assumed.

## Remaining work and physical evidence

An actual setup needs a checked chart, known face axes and mark-to-camera
binding. A driver or wood requires measured curvature and spatial dot
centers rather than projected planar points. The existing golf clips do
not contain this calibration or a verified ball silhouette at contact.
The app does not yet create a full metric contact evidence envelope
automatically from a real strike; a supplied calibrated evidence path and
the geometric solver are available. Live pre-trigger arming and persistent
metric session history are separate from post-recording analysis and the
in-view metric review. Accuracy must later be compared with independently
identified impact marks. Do not equate synthetic fixtures or CI with
physical approval.
