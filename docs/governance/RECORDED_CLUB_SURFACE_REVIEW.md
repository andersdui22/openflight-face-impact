# Recorded club surface review

This is a non-saving geometry review, not live club calibration or a verified
physical impact result. Use an original measured checkerboard-and-club clip,
same-mode camera optics, and identifiable landmarks on the visible striking
side. There is no manual XYZ input: the app triangulates the confirmed pixel
observations with the existing camera solver.

1. Choose **Review measured club surface**, then propose five usable board
   views. Correct the physical board orientation in each and mark only the
   actual visible point. The role list advances after a click. Add independent
   original views if a particular point was obstructed. Never fill a hidden
   edge or guessed centre. Roles not seen in at least three fitting and two
   separate camera check views prevent a full surface review.
2. Keep the eight physical surface fitting points separate from the four
   physical surface check points. These are different surface locations,
   even when photographed in the same camera views. The 3D separation
   check rejects relabelled or nearly coincident roles. Separate original
   payloads and distinct luminance are also required across the camera split.
3. Pick four identifiable perimeter points in order and two distinct fixed
   scale points on the same assembly. Independently measure the distance
   between the scale points and enter that one distance in millimetres.
   It is a check, not a rescaling and not the board pitch used to calibrate
   the camera. The app declines if that check disagrees.
4. Choose planar or curved and actual club hand. Confirm the same physical
   locations and visible striking side. Fit-camera poses provide a directional
   witness only; they do not supply the surface normal. Existing planar or
   curved surface logic checks the fit, independent physical samples, and
   the visible perimeter. The four-edge polygon is only the reviewed sampled
   perimeter, not proof of unobserved contour.

The screen shows the independent scale, surface, and camera residuals
separately. The 0.75 mm geometric review limit is a software candidate
threshold, not an accuracy claim. A new measured length or changed point
invalidates the previous result. It never writes a club profile, starts
recording, promotes a centre to sweet spot, or admits live measurements.

## Resume an unfinished review

Added frame annotations, the suggested frame split, and the surface/hand/span
choices are saved as a local draft keyed to the exact original recording and
the SHA-256 of the saved optics file. Reopening with different optics will
not import those picks. Reopening a draft restores the preparation only:
strike-side and independent-scale confirmations must be made again, and
any earlier numerical review is discarded. This does not save or replace
any club profile, apply a calibration, or copy camera content off the PC.

## See which physical points were reviewed

The result plots the four perimeter observations joined in their marked
order, the eight physical fitting points and the four independent check
points in the fitted face's anatomical coordinates. This is a sampled
outline, not the true face contour, a photographic overlay or a measurement
of a sweet spot. It does not change the saved draft, club geometry or live
Face Impact.

## Board-frame receipts

New marker and surface review receipts identify the ordered checkerboard
image points as well as the original frame payload. The added
`ordered_board_pixels_sha256` hashes the checked point array in row-major
little-endian float64 order. Reversing the checkerboard axes can yield two
valid fits from identical frame bytes; it changes this receipt. Matching
records provide evidence that both fits used the same ordering for that
view, not that the physical origin was correctly identified. Older reviews
remain readable but cannot provide this board-order evidence. This change
does not combine coordinate sets or admit a profile for live measurements.

## Compare with a named club without applying its geometry

Use **Compare with saved club** in the recorded surface review. OpenFlight
checks the existing named player's profile, native camera mode, exact optics
bytes, ordered marker reference and original rigid assembly clip. For the
shared views, at least three fitting and two independent check receipts
must match both the original payload and the ordered board points. Swapped
roles or a different ordered origin in any shared frame are rejected.
For an older marker review without ordered board observations, repeat only
the marker review on the existing clip; the saved optics and club stay
untouched. This comparison does not store a new geometry, change any live
settings or validate a millimetre impact measurement.

### Reuse the already reviewed image selection

After choosing the same saved club and confirming the assembly, **Use saved
club review frames** reopens the existing fit/check views without finding
them again. It checks the original frame bytes and distinct luminance, keeps
the original fit and check roles, and requires at least three fitting and
two check frames with ordered-board receipts. It transfers only indexes and
hashes, never a clicked point or physical confirmation. Switching the club
during selection cancels the pending proposal. The normal suggestion and
manual workflows remain available for other recordings and old reviews.

### Image-backed fit point suggestions (software foundation)

A protected recorded-fit comparison can propose one integer-pixel position
for an explicitly marked sample point in another original fitting frame.
The server recomputes the named club's verified frame plan and requires raw
frame receipts for both images. It does not propose centre, edges, scale or
any independent physical or camera check observations. The local raw
luminance texture must be two-dimensional and support a strong, distinct
normalized correlation peak in a bounded nearby search and a reverse
match. Flat, repeated, blurred, hidden or out-of-range evidence can be
withheld. The response is a suggestion, not a saved observation, and has no
measurement or live effect. No UI automatically inserts these coordinates.

With a matched saved-club frame plan, manually mark the first fitting
view. The other fitting views can then show **Suggest visible fitting
points**. Distinct supported positions appear dashed until each point
is confirmed against the original image, and nothing enters the saved
draft until **Add annotated frame**. Confirmed suggestions are not used
as the source of another proposal. Matching two source points to the
same target withholds both. The check views, axes, perimeter, scale
and independent sample points still require manual observations.

### Packaged software verification

The existing Windows USB fixture smoke exercise also seeds an NV12 clip
with synthetic textured fitting views. It uses the actual marker
calibration, saved-marker comparison, fitting-frame plan and fitting
proposal routes, checks the authorization failures, then confirms one
known image proposal and one explicitly withheld sample. A held-out
frame, changed hash and independent physical sample must each be refused.
The four original synthetic recording files retain their SHA-256 values.
The fixture first verifies the existing two-shot detection and diagnostic-export
path; this exercise is not a physical ELP test or an accuracy claim.

For development, the same smoke driver can run against the Python fixture:
`uv run --extra camera python tests/windows_live_face_impact_smoke.py tests/face_impact_usb_fixture_server.py`.
The Windows workflow supplies its frozen fixture executable instead.

### Keep a recorded surface review with the club

After a successful named-club comparison, the operator can explicitly
save a compact review snapshot to that club. It stores the sampled sketch,
review checks, original clip ID and split, and a digest of the current
player, club, exact optics, mode and ordered marker evidence. It does not
copy raw frames or replace live calibration. Saving the same review twice
keeps one copy; earlier revisions are retained. The Club Library hides a
stale sketch and explains that it no longer matches if the marker or
optics binding changed. The private calibration-preservation export
includes the saved snapshots. This is not a way to restore deleted raw
recordings or a certificate of physical accuracy.

### Club Library progress

The Club Library reports optics, marker geometry and surface review
separately. A green optics label means the saved fit matches the current
device and exact mode; it is not a physical strike measurement. Marker
and surface review remain review-only. Choosing a different device or
mode does not undo attached data; the guide directs the operator to the
compatible setup. A stale marker reference or unsaved edit receives
a separate next action without asking the operator to refit valid optics.

### Explain withheld measurements in Live Training and History

The compact result shows the first applicable explanation from the
saved measurement blockers. The expandable notice lists the other
known blockers and separates incompatible optics, uncorroborated ball
outline, and insufficient contact timing evidence. Shot History reuses
the same explanations for the selected saved outcome. Older outcomes
without blocker codes keep their recorded technical reason. This does
not change tracking, shot registration, calibration, or estimation.
