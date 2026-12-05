# V3.0 illustration handedness and settings simplification

The Windows Settings page no longer displays the old visual-only demo tabs
that claimed camera, recording and replay could not run. Their real controls
were already reachable from the workspace. The old browser kiosk demo is
unchanged.

The workspace remembers an explicit right/left illustration preference.
Only its uncalibrated raster is mirrored. No camera, optics, profile geometry,
face coordinates, inspection or stored measurement is transformed.

Real camera settings add **Normal Vision** as an explicit request for
driver-supported auto exposure, with cadence and motion-blur caveats.
**Balanced Vision** still restores driver brightness, gamma and contrast
without extending exposure. **High Speed Tracking** is the existing
320×240 nominal 420 FPS NV12 starter with its existing provisional controls;
it requires one matching advertised native mode. The driver reports applied
readback; none of these modes proves actual sensor cadence or image quality.

Browser tests exercise persisted artwork settings and successful/withheld
profile options against synthetic browser fixtures. No physical camera test
or automatic change of driver settings at launch was added.
