# Suggested marker labels in replay calibration

First annotate the same rigidly attached board and individual physical dots
from differing angles. Fit the candidate with three fit views and two
separate held-out views per dot. On a fresh recording frame, confirm board
axes, choose a fully labelled anchor and request identity suggestions.

The protected route re-verifies the recorded payloads and exact camera-mode
optics, refits the labelled reference, and searches the unmodified saved luma
for compact reflections. The diagnostic luminance limit is adjustable without
changing any camera settings or production tracking. The result contains only
observed candidate pixels with geometrically supported suggested labels.
Projection is a gate, not an observation. Collision, weak separation,
occlusion, missing candidates and too much clutter lead to abstention or an
actionable diagnostic. The UI never copies suggestions to clicked points.
If an operator views suggestions, that payload is no longer eligible as
held-out evidence in that review, even after reloading it. Operator clicks
remain required to add a fit view.

This suggests labels only after an initial supervised fit, not automatic
initial 3D reconstruction or physical validation. These changes do not
publish model measurements or alter camera capture or benchmark logic.
