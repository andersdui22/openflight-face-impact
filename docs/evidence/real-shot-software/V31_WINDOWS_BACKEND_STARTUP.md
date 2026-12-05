# Windows startup and recovery after the first V3 user test

Reported: Windows camera scan could not connect, with backend disconnected and
fetch failure before camera enumeration. The exact full #111 package
(`4355c42`) was inspected: CRC, SHA-256, Electron, Python, OpenCV, bundled
Media Foundation DLL and the ELP launcher passed package-level inspection.
The launcher remains radar-free. The previously working `29a7d6d` launch
path was compared; the mechanism for capturing Media Foundation devices was
not changed. Package evidence does not establish why Windows did not
start the backend on the user's PC.

Reproduced lifecycle defect: if the owned backend failed to reach health on
the first launch, the retry path applied only after a previously healthy
process exited. The preload also retained the initial unavailable state
for that page. Now a failed candidate is cleaned up before a bounded retry;
only an initial disconnected page is reloaded when the correct owned
backend first passes health. A renderer that was already connected uses
its existing reconnect path. No unrelated process using port 8080 is
stopped or trusted as the app backend.

**Settings → Diagnostics → Export startup diagnostics** opens a Save dialog.
Recent local events persist across launches. The report includes package
component presence, health and retry results, port response and recognized
failure categories, but does not include raw command output, camera
identifiers, frames or account paths. Media Foundation component presence
and backend health are not physical camera validation.
