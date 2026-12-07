# Original-frame admission for contact review

Native Media Foundation Face Impact now needs an explicit uninterrupted
delivery receipt for each departure endpoint. The live capture's configured
backend selects that rule, not the presence of optional endpoint metadata.
Both endpoints must provide a consecutive native sequence. Missing receipts
withhold the modeled face result but do not unregister the image-plane shot.
The sequence is not an exposure timestamp. Synthetic fixture behavior,
tracking and the existing contour and pose thresholds are unchanged.

Ground Impact Replay reviews the same original, verified strike window for a
separate stationary and outgoing ball track. The candidate must include two
consecutive outgoing observations, native-image optical corroboration at the
last stationary and both outgoing frames, and agree with the existing
stationary-ball and occlusion guards. Repeated original evidence, unsupported
optical contours and overlapping intervals cannot establish an order.
Neither a numeric offset from the old ball position nor either frame bracket
substitutes for actual observed physical contact.

The existing read-only Replay review can display modeled sole crossing before
or after the detected departure, or inconclusive. This does not decide which
physical contact occurred first, does not update the live dashboard, and is
not saved as a measurement.

## Optional earlier optical support

In the read-only retained native Replay edge review, the operator can try
an earlier three-frame stationary block when the nearest originals lack
a reliable edge. The search is limited to eight frame indexes before the
stored last stationary endpoint and stops at the nearest qualifying block
after the same tracker lock. All intervening originals must be continuous
and directly localized; missing, repeated, moving, or discontinuous
evidence still withholds. Only the selected three images contribute optical
pixels, and address-depth agreement is checked without trying a later
alternative based on a metric fit. The original departure, foreground
confirmation, calibrated marker pose, physical limits, and live calculation
are unchanged. No overlay is saved as a measurement.

## Separating marker and ball subpixel changes

The retained native Replay comparison can run the existing raw marker-lobe
fit and ball-rim interpolation independently on the same saved departure
pair. The marker-only comparison keeps the qualified ball fit; the
ball-only comparison keeps the qualified marker pose. Neither may rescue
an unsupported baseline, change an identity, reassign the saved
calibration, or publish a replacement impact. A comparison can withhold
one alternative without forcing the other to fail. The displayed shift
compares software models; it is not the measured error or a sensor-time
estimate. No result or profile is modified.

When a reflective dot has a clipped core, a separate opt-in comparison
can try the original unsaturated wings of the same visible lobe. Both
pixel partitions and all quadrants must support the fit. There must be at
least one qualifying clipped lobe in the pair, and all other original
marker bindings and physical limits remain unchanged. Without this
evidence the variation is withheld; neither the unclipped comparison nor
the saved impact is replaced.

## Find a board image for static two-camera setup

After selecting a finalized, local checkerboard clip with matching saved
optics, the guide can find a complete board in up to twelve sampled
originals. It skips frame indexes already used for this side and original
luminance repeated from those frames. It chooses the largest complete board
projection left in the sampled set and reopens that exact original with a
matching frame hash. Selecting a board corner order and confirming that
the physical board stayed still for both views remain separate manual
steps. The hint does not pair frames, time-synchronize cameras, fit
extrinsics, or produce a measurement.

Each side now lists only recent finalized local checkerboard clips with
the same opened camera identity and exact recording mode as its selected
optics, excluding the optics source and ordinary swing recordings. The
desktop-only list checks recorded metadata and the finalized index without
opening image payloads. The selection can be refreshed after a clip is
saved. A listed clip is not evidence that the board is visible; the chosen
original and its board are verified separately.

After a successful static review, the operator can optionally save the
frame references locally. The saved draft holds only the original indexes,
payload digests, selected board order, fit/check grouping and both optics
digests. It does not retain camera parameters, pitch confirmation,
calculated geometry, pixel data or a valid measurement. Resume requires
the same two optics contents and renewed stillness/order and pitch
confirmation; the original-frame review must be rerun. Missing or changed
recordings are not substituted.

An optics-only fit can be kept independently in the desktop application's
local static-review inventory, without creating or changing a club profile.
The exact saved candidate is available to the board review after program
restart. An existing fingerprint is never overwritten with different
contents, and no existing entry is evicted. Standalone saved optics are
not applied to the live camera or Face Impact automatically.

Use **Back up static camera optics** in Calibration to export the private
standalone optics inventory. An import is inspected locally before any
write: identical entries are skipped; conflicts and capacity overruns
reject the entire restore. Only explicitly added optics are written.
Backup does not contain original images, board-pair selections, club
profiles, live calibration, or any result or timing qualification.

When requesting another static board-frame suggestion from the same clip,
the helper now skips a nearly identical board projection even if the
luminance bytes changed. It compares ordered-corner-independent shapes
from the checksum-verified originals, using the existing checkerboard
diversity rule. It cannot infer matched physical pose between cameras;
manual frame choice and confirmation remain available.

When the club-and-checkerboard recording is open in Calibration,
**Optics for this guide only** offers separate standalone fits with the
same opened camera and exact native mode. Choosing a fit does not
activate it or change the club/live profile. The operator must explicitly
start the guide and confirm the board was fixed to the club; the backend
then rechecks the recording binding before suggesting separate original
fit and held-out views.

For a native low-light contact, both the original address-lock contour
and a fallback pair now require a continuous original delivery bridge
to the last stationary bracket frame. An older radius separated by
dropped, discontinuous, or repeated originals cannot support a measurement.
A separately qualified adjacent address pair within the uninterrupted
delivery can still support the same search. Neither alternative changes the
departure endpoints or establishes physical exposure timing.

The rolling live observer may propose a departure after its first address
samples are no longer in the retained window. If analysis of that window
cannot reproduce the same departure bracket, the candidate remains a
diagnostic instead of a confirmed saved shot. Repeated frames do not
supply independent address observations. The configured window length
and retention preferences are unchanged.

The rolling image-plane address center still absorbs small localization
jitter. If observations treated as stationary drift outside the same
stationary tolerance around the original lock, the tracker asks for a
fresh address. A moving highlight cannot indefinitely redefine that
stationary position before a later apparent departure.

When the tracker loses direct localization and then sees a ball-sized
image at the old address, it requires the usual independent stationary
observations to re-arm there. The first returning glimpse may be a
replacement ball or a reflection. This does not forbid a true outward
departure across partially hidden frames; outgoing-motion and recording
evidence still decide those candidates.

For a low-light address, two oversized bright outgoing candidates also
do not establish departure if the original, smaller address shape is
independently localized twice again just after confirmation. The size
contradiction alone is insufficient to reject motion; the returning
address observations are required. No threshold or optical fit is
changed.
