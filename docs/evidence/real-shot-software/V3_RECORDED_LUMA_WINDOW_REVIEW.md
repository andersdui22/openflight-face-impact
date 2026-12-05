# Inspect original image signal and delivery in Replay

Open an existing recording, select a frame, then choose **Inspect original
image signal and delivery**. Request up to 9, 17 or 41 original frames
around the selected position. Each reviewed payload passes its existing SHA-256
check. The results clearly identify the requested interval, even if the replay
position moves after the request.

The report separates distinct saved payloads from distinct luminance images.
Different NV12 chroma bytes, for instance, do not imply different luma images.
The longest equal-luminance run is consecutive and limited to the requested
interval. The fraction at luma code 0 or 1 uses original unscaled luma before
any preview filters (or decoded grayscale for MJPG).

Rate and intervals are from recorded host timestamps, not sensor exposures.
Identical adjacent host timestamps are counted separately. Missing, reversed,
or entirely simultaneous timestamps do not produce a rate. Skipped driver
delivery numbers are counted only with an increasing, populated sequence;
this is not a count of lost sensor exposures. Repeat runs alone do not identify
the cause of missing visible detail.

The review neither changes camera settings nor starts recording. It does not
modify archived metric history or raw payloads. The screenshot and published
test fixtures use synthetic data.
