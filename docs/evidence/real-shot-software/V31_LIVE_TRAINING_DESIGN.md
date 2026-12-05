# V3.1 Live Training visual verification

The original OpenFlight design hierarchy is retained: dark six-item rail,
light workspace, original metal club artwork at the center, one compact
top toolbar and three large signed-by-direction values below the face. The
camera preview no longer takes a separate Live column. Camera Setup still
shows its original diagnostics and controls, now before the fitted preview,
and switching pages does not remount the acquisition or recording owners.

The club artwork uses display-only registration landmarks. Axis labels and
overlaid results are based on the calibrated face outline and a uniform
model-coordinate scale; the raster illustration is not scanned measurement
geometry. For a left-handed illustration the screen direction is mirrored
but the measured toe/heel sign is unaltered. An empty view shows the same
size artwork and empty fields, not fabricated scale or a result.

Latest uses the committed estimate and its sensitivity box. All Strikes and
Heatmap use only the committed session's eligible compatible calibration
group. Points show exact positions subject to the disclosed cap. The
smoothed heatmap uses full-group bin counts, with color showing relative
concentration. All three are still conditional software estimates.

The real Chromium renderer outputs six cases at 1280×720, 1920×1080 and
2560×1440: empty 7 iron, synthetic 7 iron, synthetic driver, heatmap,
saved positions and camera setup. The included 1920×1080 montage is a
thumbnail reference; checks inspect the full-size captures. All fixture
images, data and names are synthetic. At each size, the face stage occupies
the majority of the training width and the bottom metrics fit the viewport.
The medium view also exercises the fullscreen toggle. The retained visual
differences from the original concept are a compact horizontal toolbar
instead of a second session column, and supported numeric readings only
instead of a generic accuracy badge. Reference images are not distributed.

This is developer software and visual test evidence, not proof of camera
recovery or physical precision on the owner's Windows computer.

Visual QA on the 1280×720 capture also caught the original start/stop
control falling below the first viewport during automatic registration.
The primary action now sits in the stage toolbar with short visible
labels and full accessible action names. The image remains dominant and
the viewport assertions cover both the primary action and bottom offsets.

The full suite also reproduced an older completed recording temporarily
replacing the Live camera's club list. Playback and Live selection now use
their own camera context. A real Chromium regression first fails on the
previous commit, then checks that the Quick Club remains selected after
automatically opening an earlier recording from a different camera and
native rate. The same test preserves the 18 visual captures.
