# Face Impact desktop workspace

Base: draft #101 at `03b6c5f4624b476961e8b2f86b7913594c41785e`.
The Electron entry point defaults to a dedicated desktop workspace with a
fixed navigation rail and independently scrolling pages. Browser kiosk and
passive display entry points remain available without changes to their
navigation. Classic session and diagnostic controls are still accessible
inside the matching desktop pages, not in a second navigation bar.

The menu changes presentation only. Camera preview/setup, recording
orchestration, automatic capture and profile/controller state stay mounted.
Hidden controls are non-interactive. Automatic capture does not stop when
changing pages. Live shows the latest conditional estimate and its sensitivity,
or an honest empty face, independently from demo and archive statistics.

The desktop test covers the 12 pages, key focus and touch on a small viewport.
The USB fixture test navigates while two synthetic shots arrive, checking the
unchanged camera mode and selected player/club, delivery progress, a single
start, zero spontaneous stop requests and two outcomes in one SQLite session.
The Windows packaged smoke retains checks for backend health, Media Foundation
inventory, synthetic camera and replay, archive/recovery and graceful exit.
Synthetic checks are not a physical camera test or a precision validation.
