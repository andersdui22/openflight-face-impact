# Face Impact architecture decisions

## 2026-11-25 — Media Foundation diagnostic provider

**Approved by the project owner** after PR #51, baseline
`b8f54dddbc75d9624a1a4fccc4dcfbe03c801df5`.

Use one x64 Media Foundation Source Reader DLL behind the existing Python
camera owner. Enumerate native symbolic links and activate the single exact
match. Reject a missing or ambiguous link. Do not map to a DirectShow or OpenCV
index. Use asynchronous per-sample callbacks and bounded waits in the owner.
Preserve original sample bytes and provenance alongside the existing analysis
raster and ring. Native timestamps are stream sample evidence, not sensor
exposure evidence. The app opens no device until explicit operator activation.

The provider supports diagnostic preview, controls and manual capture only.
It does not alter calibration validity, timing acceptance, measured output,
gate status or release authorization. Physical camera results remain
unverified until the device and driver are tested against independent evidence.

## 2026-11-26 — Decide recording windows at trigger time

Under the existing Gates 25–28 diagnostics authorization after draft PR
#53 (`88b40aec68b357f164b99d60c3214d842aac6be5`), retain one acquisition
owner and one ring. The selected native mode determines a bounded history.
Manual trigger requests choose pre/post counts or nominal durations within
that budget. Retain native payloads and stream diagnostic ZIPs through the
existing format. Separate driver media time, native callback QPC, host
arrival and processing observations. Keep sensor and drop metrics unknown
without evidence. See the [recording and timing evidence](../evidence/MDP_V1_2_GATES25_28_MEDIA_FOUNDATION.md).

## 2026-12-03 — Localize repeated diagnostic payloads

Keep capture, frame ownership, and triggering with the current provider
and ring. Add a readout sequence and opt-in receipt-to-export SHA-256
comparison. Preview On, Paused and Off remain renderer operations. Treat
preview state at trigger as renderer metadata, readout sequence as local
provenance and repeated payloads as evidence about bytes only. A physical
motion retest is required to assess the reported frozen frames.

## 2026-12-03 — Continuous diagnostic recording extension

The owner approved an indexed versioned recording format after PR #56.
Use one native camera reader and the existing trigger ring. The reader offers
owned frame references to a bounded writer queue. Store payload and JSONL
index files adjacent to the existing SQLite archive. Keep the v1 triggered
ZIP and session store intact. Complete recordings have an explicit result.
An interrupted writer exposes its indexed on-disk prefix as partial, and
replay and export verify frame hashes. Never derive sensor exposure cadence
from delivery timing. Gates 20–28 remain open where evidence is missing.
