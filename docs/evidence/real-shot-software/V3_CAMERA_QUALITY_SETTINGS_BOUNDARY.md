# Camera quality: do not compare buffered pre-adjustment preview images

Before the camera-reader thread applies a native settings request, clear
only the preview-quality eligibility window. The captured frame history,
device identity, acquisition session, mode and tracking remain intact.
The new window fills with host arrivals following the command, including
after an error with an uncertain or partly applied change. While empty,
a multi-frame quality review waits for a new preview image.

A driver command boundary is not verified sensor exposure timing or proof
that every reported setting applied. The driver or camera can buffer
images. The UI explains when to re-run the quality check.

Developer tests pause a simulated driver command and verify that
pre-command frames stay available for capture but never appear in the new
quality window, for both successful and partially rejected commands.
Normal triggered collection still returns the same mixed pre/post frames
because real observations are not discarded or rewritten. No physical
test has been run.
