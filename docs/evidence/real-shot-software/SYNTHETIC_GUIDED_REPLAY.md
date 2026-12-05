# End-to-end guided replay with generated camera images

The test writes separate 640×400 NV12 checkerboard and two-frame planar
shot recordings, then opens them through the normal protected replay
routes. Chromium fills the camera guide, fits on ten generated views,
checks on three different views, saves the fitted optics to a named club
and reloads the application. It selects that club on the shot recording,
clicks four marker centres and sixteen ball-rim points per original frame,
and calls the actual contact solver. No calculation or response is mocked.

The generated planar contact reference is X=9 mm, Y=6 mm. On the observed
local browser run the app displayed X=8.96 mm and Y=6.04 mm. The browser
test limits each absolute deviation to 1 mm for this synthetic scene,
checks the estimate is conditional and sensor time unknown, and checks
that a changed frame hash is rejected and the permanent history is empty.
The screenshot shows a software regression result, not camera accuracy,
physical calibration or a real strike. The already existing continuous
live-tracking test remains a separate scenario in the same browser lane.

Run with the existing dependencies:
`cd ui && OPENFLIGHT_PLAYWRIGHT_USB_FIXTURE=1 npm run test:e2e`.
