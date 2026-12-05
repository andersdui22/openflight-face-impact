# Replay and Calibration: review a ground board

Open the completed recording that shows the board on the hitting surface,
select the original frame and use compatible optics from a separate
recording. Under Calibration, open **Review the hitting surface with a
checkerboard** and detect the board. The chooser overlays the physically
confirmed +X target and board axes on that image. Enter the measured
printed-plane offset and confirm the physical placement and orientation
before running the non-saving preview.

The UI reports the unused corner reprojection error. This gives geometric
feedback without marking the ground reference as calibrated, without
saving a measurement or profile and without claiming a contact or low
point. A separate stationary ball and club sole reference are still
needed. The request uses the existing local authorization for physical
recordings and the original frame digest. Opening a different image or a
different optics selection discards a pending UI draft, not user data.

The developer browser test uses generated native NV12 board frames through
the actual local Flask routes. The screenshot is synthetic. No real camera
was operated and no measurement accuracy was physically validated.
