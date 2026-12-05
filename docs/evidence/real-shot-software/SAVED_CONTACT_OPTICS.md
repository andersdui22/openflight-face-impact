# Reuse saved optics in guided planar replay

Select a named club profile with an optics candidate saved from a
different recording of the same camera. The exact native mode must match
the shot. The review identifies whether it uses saved optics or optics
fitted during this application session. It submits the original saved
JSON text to the existing backend checks; no profile marker map or
striking-face data stands in for independent contact evidence.

Switching club or recording discards the draft annotations and estimate.
The two sibling replay sections now have distinct keys. Previously, when
the open recording named a camera, both sections used its recording ID
as their key. The browser regression on the previous source stopped
after finding duplicate club panels.

Chromium exercises saving to a named club, reloading the application,
refusing the same calibration recording, using the candidate on a
compatible shot and clearing the result on deselection. Session-only
optics still work. Endpoint and solver responses in these UI scenarios
are synthetic mocks. Separate Python checks exercise the unchanged
backend geometry and protected Flask entry point. The review is still
unsaved and physically unvalidated.
