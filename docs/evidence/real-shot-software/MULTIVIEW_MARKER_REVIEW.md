# Multi-view marker candidate

This software-only tool reuses a separately fitted checkerboard optics
candidate with matching recording camera identity and mode. It is not
automatic geometric club calibration. The workflow currently imports
independently observed dots and ordered board corners, verified against
distinct original payloads. The board must be fixed relative to the club;
a board behind a freely moved club has no rigid reference.

The solver triangulates four or five local IDs, with a minimum of three
fit and two other held-out observations for each. Insufficient ray parallax,
ambiguous registration, inconsistent residuals and duplicate frames withhold a
candidate. Some frames may omit points if every marker meets both splits.
It returns board-coordinate XYZ and separate fit and held-out residuals.
Point-to-plane departure describes the marker layout only; it is not face
surface, face center, bulge, roll or validated Face Impact. A measured face
reference and independently validated image-to-physical pipeline are needed.

Open a recording, then Review multi-view marker geometry. The UI can export
the candidate without publishing it as a club calibration. No terminal is
needed for review; annotated source data are still required. Test scenes are
synthetic, including planar and nonplanar cases and corrupted frame hashes.
