# Media Foundation camera diagnostics

Baseline: draft PR #51 at `b8f54dddbc75d9624a1a4fccc4dcfbe03c801df5`.
The [approved decision](../governance/DECISION_REGISTER.md) adds a native x64
DLL built with CMake, MSVC and the Windows SDK. Static MSVC runtime linking
keeps the app folder portable. Windows Media Foundation must be available
in the host OS, including the Media Feature Pack where needed on Windows N.

## Terminal-free ELP workflow

1. Extract the complete portable folder and double-click **OpenFlight Face Impact.exe**.
2. Attach the ELP OV9281. In the Face Impact dashboard open **Camera setup and diagnostics**.
3. Click **Scan Windows cameras** and select the exact listed device. If cameras
   have the same name, compare their identifiers by unplugging one and rescanning.
   A changed symbolic link after a port change requires reselection.
4. Check **Enable physical diagnostics**, then **Load advertised modes**.
   The query briefly opens the selected source to enumerate modes, then closes
   it. Select a supported native mode. Use 120 FPS only if the device advertises it.
5. Select driver default, auto, or manual exposure. Enter integer exposure/gain
   values in driver units if supported. Start the physical camera. Compare the
   requested and negotiated format, delivered raster, reported controls,
   observed FPS, frame age and sample timing. Driver support may be unavailable.
6. Look for **Physical camera · diagnostic image** in the preview. To change
   settings or reconnect, apply them with **Start or reconnect physical camera**.
   Stop and rescan if the link changes. The backend never substitutes a device.
7. Choose frame counts and a purpose, including checkerboard, club landmarks,
   setup or golf diagnostic. Prepare the viewed target and select
   **Record and export diagnostic** for a manual host trigger. Retain the ZIP
   and note the physical setup and target independently.
8. Stop the camera, then use either app or window close.

## Export and provenance

The outer ZIP has `diagnostic.json`, lossless luminance `capture.zip` and
original native sample payloads under `native/`. Open MJPG samples as normal
JPEGs. YUY2 and NV12 samples are stored as packed native bytes, with format and
dimensions in the manifest. For a directly viewable lossless grayscale copy,
extract an inner `.gray8` raster and prepend the PGM header
`P5\n<width> <height>\n255\n` without editing the pixel bytes. Keep the
original packages and hashes. The manifest records sample time, sample duration and Source Reader callback time
in 100 ns units, flags, discontinuity, host timestamps, device identity,
mode, controls, capture window and app SHA. Driver sequence is unknown.
A metadata receipt is stored in the existing SQLite database, separately
from admitted replay and accepted impact history.

The native DLL activates the exact unique symbolic-link entry and verifies the
requested media type again on open. Sources that only offer unsupported
formats or padded layouts that cannot be validated fail closed. Current
native modes are YUY2, NV12 and MJPG. Readback via IAM interfaces is
driver-dependent; unsupported requests remain unverified. JPEG preview
uses already-buffered grayscale frames at a separate periodic rate. The
native read waits at most 1.5 seconds for an asynchronous sample callback.
A stuck native open, teardown or driver call remains a hardware test case.
Buffer admission accounts for 4 bytes per pixel of native data plus the
analysis plane, with up to 16 pre and 16 post frames and a 64 MiB working
buffer budget. Export serialization temporarily holds additional copies.

## Evidence and pending acceptance

Windows CI loads the packaged native DLL and invokes Media Foundation device
enumeration. Controlled Python and browser tests exercise the integration
without physical input. The physical setup screenshot shows a controlled
inventory, with no camera opened. No ELP was available for Windows-runner
verification. Preview, driver negotiation/controls, CPU/load, sustained FPS,
port changes, two-camera substitution, unplug/reconnect, and real export
must be checked on the user's hardware.

Sample timestamps remain stream provenance. The analysis frames retain
the host-alias rejection marker, even when a native sample timestamp exists.
Gate 22 still needs a verified exposure clock and trigger relation. At
120 FPS a nominal sample interval is 8.33 ms; there is no contact or
subframe inference in this diagnostic feature. Physical checkerboard
quality, camera/lens revision and club/landmark evidence remain pending.
Gates 20–28 stay open.

## Operator observations from the PR #52 portable build

The project owner reported the following from the physical ELP OV9281 on
Windows against the PR #52 baseline
[`9b33dda`](https://github.com/andersdui22/openflight-face-impact/commit/9b33ddab71698625e058c10d8a2cc64a2c0a908a):

- Windows enumerated **Global Shutter Camera**. The native provider listed
  the advertised modes, opened the chosen device and reported a matching
  capture handle. The physical preview reacted to changing light and to
  the operator covering and uncovering the camera.
- Preview started at **160 × 120, 640 FPS, NV12** and at
  **640 × 480, 30 FPS, YUY2**. These are selected mode labels. Sustained
  delivery rates were not measured.
- **640 × 480 at 210.00021000021 FPS** and **1280 × 800 at
  120.00048000192001 FPS** returned “Select a valid advertised camera mode”.
  The failed attempts do not establish whether the driver can stream those
  modes.

The baseline Python API rejected native mode integers above 65,535 before
opening the camera. Controlled regression inputs reproduce the reported
decimals using numerators of 10,000,000 and denominators of 47,619 and
83,333, respectively. A third case uses 23,809 for 420.0092402032845 FPS.
The controlled ratios reproduce the labels without asserting the operator's
unrecorded native metadata. The corrected boundary accepts positive
unsigned 32-bit fields. The selection key includes the exact ratio,
dimensions and pixel format. Native negotiation still requires an exact
match. Test evidence for the fix must be checked on its own commit.

This is partial physical evidence for enumeration, identity binding and
preview. Gates 20–28 remain open. Retest the fractional modes and record
one diagnostic ZIP per mode. Note the selected ratio, format, delivered
dimensions and observed FPS. Verify start after stopping, then unplug and
reconnect, rescan if the link changes and repeat with the same physical
device. Sustained delivery, physical export, timing, calibration and
measurement accuracy remain open physical acceptance items.

## Operator observations from the PR #53 portable build

The owner reported physical ELP OV9281 enumeration, correct device identity,
live preview responding to motion, and successful diagnostic ZIP export
from the PR #53 Windows build at
[`88b40ae`](https://github.com/andersdui22/openflight-face-impact/commit/88b40aec68b357f164b99d60c3214d842aac6be5).

| Selected resolution and nominal rate | Observed delivery FPS reported by the owner |
| --- | ---: |
| 1280 × 800 at 120 FPS | 120.91 |
| 640 × 480 at 210 FPS | 209.19 |
| 320 × 240 at 420 FPS | 418.72 |

The owner reported that 13 pre + 13 post frames worked, 14 + 14 failed, and
that exported data appeared to group frames around 16 ms. The original ZIPs
were absent from this workspace and were not independently inspected. The
reported rates represent observed delivery, not sensor measurement. No
independent sample timing, sustained throughput, calibration or impact
accuracy has been established.

### Reproduced recording limit and replacement

At 640 × 480 the old start route budgeted five bytes per pixel and
`2 × pre + post + 2` slots. That is 62,976,000 bytes for 13 + 13,
and 67,584,000 bytes for 14 + 14, above the 67,108,864-byte limit.
An independent 16-frame limit applied to each side. The native readout
scratch buffer was per frame. The offline raster ZIP already allowed up to
512 frames, subject to its own byte ceiling. Mode startup now validates
format and raster independently. Record validates the total window against
the 64 MiB payload budget and the existing 512-frame format limit. NV12
uses 2.5 bytes per pixel including the analysis raster, YUY2 uses 3, and
MJPG reserves its bounded maximum of 5. At 640 × 480 NV12 the total is
87 frames, and at 1280 × 800 NV12 it is 26. At 1280 × 800 MJPG the
conservative limit is 13 total. Milliseconds convert to whole frames
rounded up using the exact native ratio. They are nominal requested
durations, with actual intervals recorded separately.

While exporting, one completed window can coexist with the next rolling
history, for at most two 64 MiB frame payload windows, plus per-frame
scratch, metadata, one cached preview, and normal application overhead.
The outer ZIP is spooled to disk above 1 MiB and streamed from the backend.
The browser download still consumes the bounded archive as a Blob. One
manual capture/export request is prepared at a time. Ring history eviction
is expected and counted separately from unavailable device-drop counts.

### Timing instrumentation and interpretation

The earlier `source_reader_time_100ns` records the Media Foundation
`OnReadSample` media timestamp, not the local execution time of the callback.
The new export includes actual QPC callback and readout observations and
their frequency, the sample timestamp and duration, Python monotonic
arrival and raster preparation completion. Interval and segment statistics
are computed within each clock domain, preserving repeated, negative and
long intervals as observed. Payload hashes identify adjacent equal bytes
in the ZIP. Equal bytes or timestamps alone cannot establish duplicate
exposures. The diagnostic UI reports live statistics, buffer occupancy and
evictions, received/processed/last exported counts, and JPEG encode count
and wall time. A dropped-frame total and the sensor-exposure clock remain
unknown.

The Source Reader issues one async request at a time. It waits for its
callback, copies the sample and prepares the raster before issuing another
request. Thus USB/driver scheduling, callback dispatch, same-thread copy
and decode, or host scheduling could influence the apparent cadence. A
roughly 16 ms spacing alone does not identify USB batching or Windows timer
resolution. Preview uses the existing ring on independent HTTP workers.
Diagnostic preview now bounds JPEG encoding to one job at a time with a
100 ms cache interval. It never submits a capture request. There is no
timing repair, timer-resolution change, or second acquisition queue.

The provider queries `IAMCameraControl::GetRange` and
`IAMVideoProcAmp::GetRange` on the open source. Controls use native driver
units. Range, step, default, auto/manual capability, acceptance and readback
are reported only when the driver supplies them. Start/reconnect applies
the operator's selected controls to the same exact device. Support on the
physical ELP and its driver requires retest.

For the next test, export an otherwise unchanged mode with **Pause preview**
and again after **Resume preview**. The control only stops preview requests. Repeat at 120, 210 and 420 FPS. Preserve
the original ZIPs. Compare adjacent sample, QPC callback and host intervals
together with native readout, Python preparation and preview costs.
Gates 20–28 remain open.

## Physical capture-integrity evidence and follow-up

Three operator-provided archives from `631dcf1` were independently checked.
All contained 20 pre-trigger and 20 post-trigger NV12 frames, 640 × 480 at
the exact rate 10000000/47619. All native and grayscale SHA-256 values matched.
The three exports contained 34, 1 and 17 unique native payloads. Sample
intervals over 10 ms occurred 11, 12 and 12 times out of 39, and callback
medians were 0.516, 0.400 and 0.389 ms. The host clock was quantized to
0 or 15–16 ms between frames. The burst pattern was already present in
the Source Reader media timestamps and native QPC callback observations.
The data does not localize the origin to USB, driver, sensor or Source Reader.

The operator additionally reported continuous movement with preview paused,
40 distinct driver timestamps and only one unique valid NV12 payload.
That fourth archive was not available for independent analysis. The
reported exposure readback of -6 and gain of 16 are driver units.
Neither proves exposure duration or a relationship with repeated payloads.

The native callback holds a COM reference to the sample until readout. The
DLL copies into reusable caller scratch, and Python's `ctypes.string_at`
takes an owned immutable bytes copy. The ring stores that bytes object
and an independent luminance raster. Trigger retains those frame references.
Preview JPEG reads a raster from the ring only. Renderer pause/off stops
image requests and never controls capture. The paused canvas holds its own
display copy. Optional tracing hashes the immutable bytes at Python receipt
and checks that hash again at ZIP export. It does not hash in the callback
or expose a driver sample identifier. The DLL sequence counts successful
native readouts per handle. It is not a sensor sequence or drop counter.
The export records the renderer's reported preview state at trigger time.
Python processing uses its own performance-counter pair, separate from
the pre-existing timestamps and their measurement rejection semantics.
Gates 20–28 remain open pending physical evidence.

The setup panel offers four provisional NV12 profiles. A profile requires
one advertised raster/format/rate match, and manual values are checked
against the opened driver's range and step. Users apply controls on
start/reconnect. For High Resolution, the proposed 20+20 recording is
larger than the existing 26-frame budget. Change the window before
recording; camera startup remains independent. Per-camera browser
preferences restore the last requested mode and controls after a new mode
scan verifies the mode still exists. Enhanced Preview applies display-only
brightness, contrast and gamma to the live image or frozen canvas.

Auto Brighten uses the latest sampled source luminance to set renderer-only
brightness. Histogram and raw code statistics run on the camera status
request worker using a bounded sample of the existing luminance raster.
The nominal signal range is unknown with the current provider contract.
These setup diagnostics cannot establish clipping or Face Impact suitability.

Across the three independently checked archives, 71 of 120 frames share
exactly one payload. Its Y plane is uniformly code 1 and its UV plane is
uniformly code 128. Other frames show spatially varying luminance. This
identifies the repeated content as a flat near-black raster; it does not
identify why the driver delivered it. Microsoft defines
[CameraControl_Exposure](https://learn.microsoft.com/en-us/windows/win32/api/strmif/ne-strmif-cameracontrolproperty)
in base-two log seconds. If the device honors that contract, -6 corresponds
to a nominal 15.625 ms, versus the 4.762 ms mode period, and -9 to a
nominal 1.953 ms. Actual integration time and its effect on repetition
must be tested. The [Source Reader](https://learn.microsoft.com/en-us/windows/win32/medfound/source-reader)
does not supply a presentation clock or establish exposure time.

## IR setup and recording dependencies

The operator reported a visible ball, club head and moving reflective dots
under IR, 40 distinct payloads, and matching receipt/export hashes at the
announced 640 × 480 NV12 mode near 210 FPS. The five newly named archives
were not available to independently verify those reports. The earlier
16 ms grouping remains open. Sensor exposure cadence, full-speed blur,
contact and ball departure remain unverified.

Face Impact – IR Tracking proposes manual driver exposure -4 and gain
100 with 20+20 frames. The existing opened-device capability checks
and exact mode selection remain in force. This is diagnostic setup,
with IR illumination recommended and no physical exposure conversion.
Fullscreen uses the same preview element and a renderer-only viewport.

The next development dependency is a reviewed continuous diagnostic
recording contract. The existing 64 MiB snapshot capture and replay
contract cannot admit 5–15 s at the announced native rates. Any extension
must define bounded streaming, disk admission, recovery and replay of
partial recordings while preserving the original snapshot path. The
current gate allows manual diagnostics. It does not open production
automatic triggers, physical calibration, estimator changes or gate
closure. Those require the corresponding MDP dependencies and approval.

## Continuous diagnostic recording

The owner separately authorized a versioned extension after PR #56.
Continuous capture uses the same camera owner and unchanged manual trigger
ring. The queue retains existing owned frame references under a 32 MiB
native-payload budget, plus object overhead and one writer frame. Capture
never waits for disk I/O. The writer streams native bytes and a flushed
JSONL index into a sidecar directory adjacent to the existing SQLite
archive. The default trigger ZIP and offline session data retain their
formats. A stopped or interrupted run has an indexed on-disk prefix.
Missing completion metadata or a truncated indexed tail is reported as
partial. Recovery targets process interruption, not filesystem failure
or guaranteed durability after power loss.

Maximum duration is 15 seconds and the native payload cap is 2 GiB.
The start estimate uses the selected mode and a conservative native sample
size. Admission preserves a 64 MiB free-space reserve at the initial check.
A stopped or overrun recording reports received, written, rejected or
unwritten frames observed by the recorder; sensor-side drops remain
unknown. Export needs disk space for a temporary ZIP, then streams the
download. Frame replay validates checksums and follows native callback
intervals when available, otherwise positive host intervals. Playback
through the HTTP preview path is suitable for inspection and stepping;
it cannot guarantee real-time 210 FPS rendering.

The artificial fixture timestamps in tests
are software test data only. Timing groups around 16 ms and physical
throughput at the nominal 96.8 MB/s have not been independently resolved
or verified by this extension. Production detection, tracking and
physical measurement remain subject to the existing validation gates.

The recording viewer also supports an adjustable offline luminance mask
and the existing unlabelled bright-marker extractor for three or four
expected candidates. Ambiguous sets stay ambiguous. These views process
only the decoded replay copy. They do not assign club identities, run in
the capture loop, or alter the recorded native bytes. Ball/marker
separation, calibrated identities and temporal tracking need their
corresponding observations and validation criteria.

A local software throughput check supplied 600 synthetic 460,800-byte
NV12 payloads at 210 deliveries/s. The writer saved 276,480,000 bytes
in 2.854 s, approximately 96.9 MB/s, with zero rejections. This check
used the cloud filesystem and repeated synthetic bytes. The target
Windows disk, camera delivery and long-run thermal behavior remain
physical acceptance items.

## Offline ball and marker observations

The owner reported full-speed swings with visible ball and four
asymmetric retroreflective dots at 640 × 480 NV12, requested 210 FPS,
exposure -6 and gain 100 with external IR. Reported replay photographs
showed partial overlap and temporarily fewer visible dots. The original
new NV12 recording could not be independently accessed. Sensor exposure
duration, optical movement, contact and physical accuracy are unverified.

The proposed IR profile now uses -6 as a driver value. Saved values are
preserved. Offline analysis reads and verifies one payload at a time,
extracts one sufficiently large round candidate or rejects ambiguity,
excludes the selected ball region before extracting unlabelled dots, and
tracks stationary/repeated/missing/displaced observations. A candidate
transition is for inspection and cannot trigger a shot. Shape score is a
geometric heuristic, not confidence in a calibrated measurement. Actual
timestamp differences are summarized without a nominal-frame-rate
substitution. Report JSON remains local and does not change originals.

Compact analysis export includes JSON, observation CSV, annotated PNG
thumbnails and a contact sheet. The sheet selects up to nine frames
around the departure candidate or explicitly falls back to the recording
midpoint when no candidate exists. It is an inspection artifact and
holds no calibrated contact estimate.

### Offline continuity and candidate-shape diagnostics

The follow-up builds on PR #60. Repeated or missing frames invalidate an
unconfirmed relocation. A stationary reflection away from the previous ball
position cannot confirm departure by being detected twice. Confirmation
requires successive, directionally consistent outward displacement.
The stationary reference expires after five missing or repeated observations.
These limits are expressed in observations, without a presumed sensor period.

Offline marker diagnostics now preserve subpixel centers with contour area,
bounding box, circularity, elongation and in-contour peak luminance.
Elongation is an image-plane diagnostic, not measured motion blur.
Candidate order does not assign physical IDs. Reports retain delivery
sequence and callback clock frequency when supplied, and count zero and
negative timestamp intervals without replacing them with nominal timing.

Physical marker identity requires independently labelled marker geometry
and evidence of its validity. Pose, contact timing, automatic trigger
and Normal Mode remain outside the verified offline scope.

### Payload provenance before persistent marker identification

The operator reported 1,051 received and written frames, zero rejected, 632
unique payloads and 419 repeats. Checksums and archive integrity were
reported valid. The operator reported unique frames 0–412, 210.25 FPS
delivery in groups of 3–4, continued 16 ms timestamp groups, four dots
visible at 407, a stationary ball at 408, and displaced ball at 409
with incomplete marker separation. Reported dot height grew from about
4–5 to 7–8 pixels. Driver exposure -7 and -8 were reported too dark.
The original recording was unavailable for independent verification.
The provisional profile stays at -6 and gain 100. No exposure timing,
contact, or physical measurement is established by this report.

Offline analysis now traces any repeated payload to its first indexed
frame, including nonadjacent repetitions. It separates payload identity
from delivery-sequence continuity and observed clocks. Repeats and invalid
sequence changes cannot confirm an offline departure. Sequence gaps reset
continuity. Native sequence gaps are delivery diagnostics, not proof of
missed sensor exposures.

The present Gate 20/21 authorization covers image-plane candidates,
uncertainty and offline temporal diagnostics. Persistent labelled P1–P4
tracking needs explicit authorization of its gate scope and a verifiable
reference for an asymmetric marker layout. The reference needs labelled
marker coordinates and their coordinate system, footage tying those labels
to the observed dots, and an acceptance fixture for ambiguity, occlusion,
reacquisition and duplicates. Pin the reference revision to exports. Pose,
contact and physical impact remain separate gate decisions.
