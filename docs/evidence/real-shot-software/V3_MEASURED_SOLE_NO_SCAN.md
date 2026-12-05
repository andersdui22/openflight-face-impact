# Ground replay without a 3D scan

The existing calibrated replay can use independently sampled sole points
instead of a registered scan. The model requires explicitly named points
from the actual contact-capable region in the exact measured face frame.
Repeat the same points with independently identified evidence. Point spread
and repeat disagreement are checked, and the original measurements are
kept unchanged. They are not averaged, filled or flattened.

This route models only sampled sole points and cannot infer missing parts
of the underside. A separate ground plane, address ball and calibrated
club markers are still required. Replay result provenance distinguishes
the two named measurement sets from a scan hash. The existing optional
registered mesh route is unchanged. No new hardware is required for the
software functionality; physical setup and accuracy remain to be tested.

Generated measurements and original-image replay tests recover separate
known model outcomes without a mesh, and reject collinear geometry,
conflicting repeats and unconfirmed physical inputs.
