# Preserve a saved OpenFlight optics fit

Scope: owner-authorized recovery of existing named camera and club data from
portable Windows without opening hardware or modifying the prior installation,
profile, archive or recordings. This does not change benchmark infrastructure,
promise a physical result or restore arbitrary unvalidated vault entries.

## Provenance and persistence

- The checked portable base is `5aa7195c83f9dc860cccba0f853ae481c2c48d3a`.
  The build stages Electron as `openflight-face-impact-portable` and loads
  its original local-file renderer. Electron persists named club data in the
  app's own Local Storage under its Windows user-data directory (normally
  `%APPDATA%\openflight-face-impact-portable`). The rescue reads logical
  OpenFlight keys via an isolated snapshot of that storage, not a transplant of
  browser data. It does not open a user's browser profile.
- The named club bag key is `openflight.face-impact.player-club-profiles.v2`
  (legacy: `openflight.face-impact.club-marker-profiles.v1`). A club saved
  with the camera/mode-matched optics action stores `calibration_json`,
  including the camera matrix, distortion, board definition, source recording,
  fit/hold-out frame hashes and quality. `reference_px` is the ordered pixel
  reference. Additional bound geometry, face reference and ball radius exist
  only if the corresponding values were saved. The “Continue…” button alone
  changes the screen; it does not persist an unsaved candidate. The existing
  ordinary player/club backup deliberately strips optics and measured bindings;
  it cannot recover this fit alone.
- The underlying recorder's default location is
  `%USERPROFILE%\.config\openflight\profiles.face-impact.recordings`,
  derived from the backend profile path. A separate `profiles.face-impact.sqlite3`
  holds shot history; this rescue does not touch or include that history. It
  optionally recovers only byte-verified fit and hold-out frames whose saved
  hashes match the matching original recording. An index is not evidence that
  a reference photo was saved separately or that the fit was physically valid.
- Camera identity, mode restore and camera profile preferences are separate
  Electron OS user data, not a published calibration. A saved numerical camera
  matrix cannot be reconstructed from just a reprojection error. This kit does
  not admit any result for metric use.

## Run

Close OpenFlight. Extract all four export-tool files alongside
`OpenFlight Face Impact.exe` if automatic discovery cannot find an installation.
Double-click `Export OpenFlight Calibration.cmd`. It writes a new ZIP to the
desktop and prints its exact location. No uploads, browser caches, cookies,
passwords, full capture directories or training history are included.
The Windows packaged test uses an independent Chromium storage fixture, checks
original file hashes before/after, checks calibration and exact frame payloads,
and rejects export of an unrelated storage key.
