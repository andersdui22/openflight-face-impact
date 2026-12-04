# Live camera controls and diagnostic views

This candidate extends the existing native Media Foundation handle and leaves the
ELP launch, advertised modes, original raster and recording format unchanged.

Open Camera setup after connecting the ELP. Live camera controls appear once the
selected handle matches. Opening the panel reads driver capabilities, defaults,
step, current mode and value. Apply while preview continues. A driver may accept
a write but return a different value. Treat requested, accepted and reported as
distinct. Restore Factory Defaults applies numeric driver defaults only to
manual-capable controls; it cannot infer a factory auto/manual mode or reset an
unsupported control. Custom live profiles belong to one device. The previously
tested High-speed IR preset remains named “Face Impact – IR Tracking”.
Balanced Vision starts from driver brightness, gamma and contrast defaults
without changing exposure or gain; usability requires a comparison on the ELP.

This increment probes the standard IAMCameraControl and IAMVideoProcAmp
properties. It does not expose separate Kernel Streaming / UVC extension unit
controls (including anti-flicker and low-light compensation if present there).
The mock inventory never proves that an actual ELP reports a control's range.
The driver reports units, not measured integration time or optical gain.

Use the diagnostic preview selector to compare raw, marker mask, ball mask,
tracking candidates, and face edge/outline candidates from the same raw raster.
Preview filters do not affect recording bytes or established tracking decisions.
A visible outline or contour is not calibrated geometry. The existing opt-in
payload checksum exposes counts of byte-unique native payloads and repeats over
up to 256 samples. Host delivery FPS is not sensor FPS.

Development checks use invented ranges and a synthetic UI device. Existing
authorized dark IR excerpts produce diagnostic masks but do not validate brighter
settings or face outlines. On Windows, compare driver readback with short
recordings at unchanged short exposure, using the same mode and lighting. Retain
the working IR preset until a brighter setting demonstrates both clean ball/face
contrast and short blur at similar observed delivery rates.
