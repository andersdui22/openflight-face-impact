# Conditional automatic Face Impact in live training

Prerequisites are a **named club**, saved held-out camera optics from the
exact native mode, a one-time mapping between its saved reference pixels
and independently measured face-local dots, an independently measured
face outline and ball radius, and both measured radii for a curved face.
Open Live Face Impact setup on the saved profile and verify the binding
once. Editing the optical calibration or reference invalidates the live
setup. Missing or invalid input still allows ordinary shot registration.

For each confirmed departure, the existing capture worker uses two
distinct adjacent images and the earlier stationary ball lock. Software
corroborates the detected ball against closed raw-luminance contours at
three levels, rejects unsuitable outlines, derives a conditional sphere
center and solves pose from at least four strong, identified dot
observations per endpoint. Inferred and weak dot coordinates never feed
the live metric solver. The existing face solver is used after a unique
approaching crossing is supported by the interpolation and sensitivity
band. A crossing outside the face, unstable contour or insufficient
geometry yields an explicit withheld outcome and no millimetres.

The software-sensitivity range is conditional on the supplied geometry
and model. It is not physical accuracy, confidence, a measured timestamp
or a substitute for calibration validation. The normal live worker saves
one record with provenance and no raw frame pixels. Valid estimates can
be viewed after reload and are grouped separately in estimate heatmaps.
Excluded or unsupported outcomes do not count as metric results.

## Software evidence

Generated planar and curved recordings exercise original NV12 frames,
the unmocked worker, optical solver and SQLite. Negative cases include
blur, clipped or merged edges, low contrast, insufficient observed dots,
different optics/native mode and lack of an approaching crossing.
The Chromium USB scenario verifies one-time setup, automatic detection,
conditional impact shown after reopening the archive, and a heatmap with
the saved estimate. It is generated data, not a physical camera test.

The optional Studio continues to show reviewed model candidates. Their
picked geometry is not automatically admitted to live measurement.
Direct registration of a saved Studio model to verified optical IDs
and physical validation remain separate.
