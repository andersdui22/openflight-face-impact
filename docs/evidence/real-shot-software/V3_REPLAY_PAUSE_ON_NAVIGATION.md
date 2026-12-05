# Replay doesn't compete with Live training

On the desktop, leaving Replay pauses playback at the selected frame rather
than continuing to fetch and decode recordings in a hidden view. An in-flight
Replay image request is cancelled in the browser, and displayed image URLs are
released when no longer needed. Returning restores the same position, view and
settings but requires pressing Play to resume.

The secondary manual clip controls poll only when their Replay view is visible.
The live registration and recording status stay mounted and continue on the
existing backend; navigation does not start or stop recording or the camera.

The Chromium regression first showed eight new replay-image requests after
returning to Live on the previous build. On this fix it observes more than one
normal live-status poll with no additional replay-image requests, and verifies
the same timeline position on return. This is a request-count measurement with
synthetic frames, not a hardware, CPU or tracking-latency measurement.
