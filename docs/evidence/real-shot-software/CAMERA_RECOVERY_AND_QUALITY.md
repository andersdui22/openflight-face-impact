# Camera recovery and image quality review

This extends the existing camera owner. In Camera Setup on the portable app,
select the device and exact advertised native mode. Enable remembering the
camera before starting it. The next Face Impact dashboard open will request
that exact identity and mode. A single recovery worker waits for the selected
device (never switches to a different device, index or lower-speed mode).
Stopping the camera explicitly turns the saved automatic request off. A
disconnect ends the current recording; reconnect does not quietly resume it
or discard the recording's interruption.

Image Quality Review samples one current buffered raw frame. It describes
luminance distribution, candidate contours, observed host delivery and optional
rolling byte-repeat counts. A suggested threshold is preview-only and never
edits the capture controls, production tracker or stored raw image. Preview
filter profiles are stored separately from camera controls. A single image
cannot verify motion blur, true physical exposure, sensor timing or measurement
quality; the dark IR profile remains available unchanged.

Development evidence: a simulated physical source covered unavailable, wrong
identity, disconnect, successful exact-mode reconnect, and explicit Stop;
Chromium covered saved-device behavior and preference clearing. The complete
camera setup remains a software test and does not request hardware validation.

The additional Windows controls use the documented
[power-line frequency](https://learn.microsoft.com/en-us/windows-hardware/drivers/stream/ksproperty-videoprocamp-powerline-frequency)
and [automatic exposure priority](https://learn.microsoft.com/en-us/windows-hardware/drivers/stream/ksproperty-cameracontrol-auto-exposure-priority)
properties. Controls appear only with a consistent driver range and readback.
The value called Automatic in anti-flicker is a frequency selection, not the
camera exposure mode. Low-light compensation is writable only when the driver
reports automatic exposure and may allow a lower frame rate. Neither option is
forced on by restoring the connection.
