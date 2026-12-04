# Face Impact architecture decisions

## 2026-12-04 — Benchmark Harness Integrity closed

Anders Nørgaard approved, at 11:58 CET on 4 December 2026, the merge of
PR #66 into its base, formal closure of the gate, and the move to the
next phase. Audit #6 was PASS at
`465d381c46fd0f1bc986b664650cba49ef4edc94`. The merge commit on
`mdp-v1.2/gates20-21-benchmark-v1.1-tracking` is
`35da419c8ec15d7e3eb7ed8834e9d1a1170932de`. Merge to `main` was not
approved.

O6-1, O6-2 and O6-3 stay non-blocking. R5-1 through R5-5 stay known
non-blocking observations, including the unfixed 3 px identity score.
Benchmark V1.1 scoring, labels and acceptance criteria are unchanged.
Benchmark B was not used.

## 2026-12-04 — Real Golf Shot Tracking iteration 1 opened

The same owner approval opens one bounded gate on base
`35da419c8ec15d7e3eb7ed8834e9d1a1170932de`. The work may add an
image-plane shot tracker beside the existing offline analysis, show that
result in the current recording view, and ship the existing Windows
portable build. The private benchmark package stays with the auditor and
must not be used for tuning. Benchmark B must not be used. Rapsodo
MLM2PRO and ConnectorNext stay out. Synthetic tests do not prove real
shots and do not close physical gates. No general refactor is included.
The gate does not authorize a merge or a release.

## 2026-12-03 — Benchmark Harness Integrity gate opened

Baseline `362396ce7ac5454963f7f7a879f473cad11c17e8` on
`mdp-v1.2/gates20-21-benchmark-v1.1-tracking` (draft PR #65).

The benchmark runner must fail closed before replay unless the checkout
is the worktree root and its HEAD equals `--commit`, strict porcelain
status is empty, the transfer archive matches the pinned package
SHA-256, and `tools/PR63_Config.json` matches the caller-supplied
`--frozen-config-sha256`. That expected digest is independent of the
archive. Verified path, canonical hash, and raw hash are recorded in
`manifest.json`. Git commands ignore `GIT_*` environment values and
local or global status/exclude overrides passed on the command. A
tracked `.gitignore` or `.git/info/exclude` can still hide untracked
paths, and paths outside the checkout are not inspected.

Independent QA returned **FAIL** at
`bbf86d349e63941c909b43532068bc742fdfb7c8` because the first
implementation checked root `frozen_config.json` and a bypassable
`git status --porcelain`. The corrective tests failed on that SHA and
pass after the fix. Audit #2 returned **FAIL** at
`aa91e407c0ce9c2c5bdff8a3622fdc28cf96cb1b` because assume-unchanged and
skip-worktree edits, a reopened transfer path, and the process
`PYTHONPATH` could still change what ran. Round 3 hashes and extracts
one staged archive handle and launches `python -I` against a snapshot.
Audit #3 returned **FAIL** at
`d4ade130ddd4c8b281c0d77e77ec8d1c4e3dded3` because that snapshot came
from `git archive`, which dropped or rewrote committed symlinks and
honored export attributes and replace refs. Round 4 copies blob bytes
with `git cat-file` and checks each path, mode, and blob id. The shim
treats `PR63_CONFIG` as the loaded object, not a path. Dangling links
outside `src/` stay in the snapshot; a dangling link under `src/` is
rejected. A synthetic end-to-end run of the real analyzer is not
evidence about the private benchmark package. Audit #4 at
`1dc7e7f3021af7265d0b622f77998b2a3cfe81bc` found the isolated launcher
could not import a packaged sibling such as `transfer_input`, and the
shim required `CONFIG_PATH`, preloaded `openflight`, and left
`snapshot_pins` empty on a snapshot with no `.git`. Round 5 puts the
verified `tools/` directory on the isolated path after snapshot `src/`,
accepts `CONFIG_FILE` as the sibling filename, checks that file's raw
and canonical hashes before `run`, and writes commit-blob pins
`{"<file>.py": {"sha256": "<hex>"}}` when the snapshot has no `.git`.
The adapter creates the `openflight` namespace itself. The probe stays
a separate process. A green synthetic fixture is not a private-package
score. Audit #5 at `54bb2c8e14cd2e83b3ca86e858dba0ba0ad2960c` showed
the pin file listed every direct camera `.py` file. The original
adapter requires exact equality with seven module names. Round 6
writes only those seven commit-blob hashes. Other tracked camera
files stay in the verified snapshot and are not pinned. A missing
member of the seven fails closed.

Trust boundary: the supplied commit, the supplied config digest, the
Git object store, the `git` binary, and the interpreter plus its venv
site-packages are the trusted base. Working-tree edits, environment
paths, and the original zip path are not. A tracked `.gitignore` or
`.git/info/exclude` can still hide untracked paths from status. The
kernel and root user are outside this control.

Analysis metadata still reports the effective `max_area_px` cap. The
internal scorer's identity total remains the 3 px association; that
defect is documented and not fixed. Benchmark B is untouched and
benchmark results stay unknown.

This gate was closed on 4 December 2026 at 11:58 CET. See the closure
entry above. Tracking behavior, labels, acceptance criteria, Project Law,
and the Master Development Plan were unchanged by that gate. Merge to
`main` and release were not authorized.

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

## 2026-12-03 — Store measurements by default, retain diagnostic media by choice

The project owner approved a permanent storage policy in the request
“OPENFLIGHT – PERMANENT LAGRINGSSTRATEGI”. This amends Project Law 1.0
and the MDP V1.2 baseline. The reason is to retain useful shot history
without accumulating full recordings during routine play.

Normal Mode uses the existing camera owner, bounded RAM ring and session
store. An automatically registered shot requires confirmed ball departure.
A committed result or explicit unmeasurable status precedes release of the
shot's frames and automatic rearming. Diagnostic capture and export remain
operator-initiated. Preserve existing diagnostic files. Any later optional
retention of uncertain-shot frames requires explicit opt-in and a bounded
budget.

This is a product requirement and acceptance criterion. It does not activate
production tracking, declare physical acceptance, or expand the continuous
diagnostic recording implementation gate. MDP Gates 14–15, 16–24 and
26–28 govern implementation and Gates 29–32 govern physical acceptance.

## 2026-12-03 — Authorize offline geometric and temporal marker tracking

The owner explicitly extended the previous unlabelled-only Gate 20/21
scope after PR #62. Resolve correspondences with bounded image-plane
geometry and reject ambiguous assignments. Separate predictions and actual
image observations. Use local track IDs by default and bind labelled
results to an independently supplied reference revision and its image hash.
The owner retained the provisional ELP profile and excluded metric pose,
contact calculation, publication, production activation and gate closure.
