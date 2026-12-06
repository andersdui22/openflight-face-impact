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

## Reusing a saved fit and reviewing a rescue ZIP

The calibration screen can read existing named club optics after a restart.
It treats each exact opened device and native mode separately. It does not
choose automatically among distinct matching fits. When using optics in
another club draft, it offers only an optics-only candidate; club-specific
geometry is never transferred from another profile. The two-camera static
review offers saved candidates explicitly rather than automatically changing
their assigned camera. No existing records, user profile path, or shot
history are changed by discovery.

The internal read-only `review_rescue_zip` function verifies the export
SHA-256 manifest, selected club and camera mode, and the original frame
hashes stored in the candidate. It then independently refits those saved
checkerboard images, checks the held-out split and compares the resulting
pixel-to-ray map with the saved map across a grid. The current review-only
equivalence limit is 0.25 pixel. It neither substitutes a new fit for the
saved fit nor marks the camera or any metric Face Impact result physically
validated. A missing source tag in an early rescue is reported separately;
a different source tag is refused. Missing raw evidence prevents this
offline refit but does not erase the existing calibration.

## Portable window preview

The local desktop camera-setup route `calibration-rescue-preview` accepts
one bounded backup ZIP, with an optional explicit exported profile and club.
It looks at the actually opened Media Foundation handle and exact delivered
native image mode, not a camera name, claimed upload setting or fixture.
An unambiguous matching profile can be reviewed directly; multiple matches
only return a selection list. It returns an optics-only candidate with unchanged numerical optics and the
saved file digest only if the
verified original-frame fit and held-out fit reproduce it. If the camera or
mode changes during the review, the result is withheld.

This route neither imports a complete profile nor starts or changes the
camera, and the ZIP is not saved. A successful response is an optics
candidate for a subsequent explicitly chosen setup, not an installed
calibration, club geometry, consent to replace existing data, or physical
Face Impact validation. In the portable app, open Settings → Calibration → Reuse optics from backup.
After review, use the explicit Club Library button to offer the candidate to a
compatible draft. The review and the hand-off do not save or replace a club.
