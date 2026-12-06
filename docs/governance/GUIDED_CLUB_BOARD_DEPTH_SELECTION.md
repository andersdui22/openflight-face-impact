# Guided club calibration: recover a better fitting view

The existing image-space ranking first proposes three fitting views and two
independent check views. With compatible camera optics, if the three fitting
views have valid board poses but weak board-center direction separation, the
program can reuse one better view already in the same bounded original sample.
No new capture or button is required. The first two fitting frames and both
check frames keep their original roles and frame receipts.

Alternatives are only distinct unused board observations from the
hash-verified sample. Check frames are excluded before the search. No club
marker is read or fitted during this step, and there is no replacement after
annotation begins. We choose the highest board-center separation with original
frame index as the deterministic tiebreaker. Replacement requires at least
five degrees in the conservative proxy and at least one degree improvement.
Wrong camera optics, an unresolved original pose, existing adequate
separation, or lack of a viable spare preserves the original plan. A spare
with unreliable corners or pose is not eligible. The same weak-depth advice
remains when the existing fitting frames cannot be improved.

Unconfirmed board axes are folded conservatively, so the proxy can underestimate
separation. It is an estimate about the board center only: it is not marker
parallax, absolute accuracy, calibrated club geometry, or a physical
measurement. The actual marker fit and its independent validation still use
their own gates. The named club's saved-view reuse is unaffected.

The synthetic NV12 regression locks check frames 7 and 21. The weaker fit
9/13/15 becomes 9/13/19 using a previously unused translated image, not
check frame 21 even though that view has greater geometric translation.
Changing bytes in the selected spare is rejected. A clipped spare, existing
adequate fit or incompatible image dimensions cannot trigger replacement.

After fitting, the marker candidate also reports a fixed-optics, fixed-board-
pose depth sensitivity for each point (mm per one-pixel Euclidean norm across
the stacked fitting observations). It comes from the board-Z row norm of the
pixel projection Jacobian's pseudoinverse. It does not use or alter the
held-out observations, change the fitted coordinates, or enter any readiness
gate. Prefer more diverse views if depth is sensitive; this is a local
conditioning indicator, not a physical uncertainty bound.
