# LUKKET — Active Change Gate: Benchmark Harness Integrity (2026-12-04)

Status: **LUKKET / PASS**.

Uafhængig audit #6 gav PASS på kode-HEAD
`465d381c46fd0f1bc986b664650cba49ef4edc94`. Alle seks officielle
benchmarkkørsler matchede baseline. PR #66 er merget med merge-commit
`35da419c8ec15d7e3eb7ed8834e9d1a1170932de` ind i
`mdp-v1.2/gates20-21-benchmark-v1.1-tracking` (PR #65). Merge til `main`
er ikke godkendt.

Ejeren Anders Nørgaard godkendte 4. december 2026 kl. 11:58 CET tre ting:
merge af PR #66 ind i PR #65-basen, formel lukning af gaten og overgang
til næste fase.

O6-1 til O6-3 er ikke-blokerende og rettes ikke her:

- O6-1: mode og type for de syv pin-poster tjekkes ikke eksplicit. En
  symlink eller gitlink giver stadig mismatch eller fejl, så kontrollen
  er fail-closed.
- O6-2: manglende `recording_observations.py` afvises i runtime-proben
  med exit 2, før den nyere pin-kontrol nås.
- O6-3: den nye pin-fejl afsluttes med exit 1 via `SystemExit`, ikke en
  kontrolleret exit 2.

R5-1 til R5-5 forbliver kendte, ikke-blokerende observationer fra audit
runde 5. Audit #6 holdt dem åbne uden at gøre dem blokerende. Den
tilgængelige audittekst nævner dem samlet: pins skrives ikke i
`manifest.json`, `python -I` kan efterlade `.pyc`-filer,
`--package-sha256` kan tilsidesætte pin'en, identitetsscoring ved 3 px
er urettet, og en ny fejl bruger exit 1 frem for kontrolleret exit 2
(R5-5, samme forhold som O6-3). Denne lukning retter ingen af dem.

Scoring, labels og acceptkriterier for Benchmark V1.1 er uændrede.
Benchmark B er ikke brugt. Gates 29–32 er ikke lukket.

---

# Active Change Gate — Real Golf Shot Tracking (iteration 1) (2026-12-04)

Status: **ÅBEN**. Implementering er autoriseret af ejerens faseovergang
4. december 2026 kl. 11:58 CET og af den efterfølgende opgave, som
afgrænser netop denne gate. Base-SHA er merge-commit
`35da419c8ec15d7e3eb7ed8834e9d1a1170932de`.

## Formål

Gøre den eksisterende ét-kamera-pipeline bedre til at følge køllehoved,
bold, afgang, slagpunkt i billedplanet og gentagne slag, og lægge en
Windows-testversion klar, så ejeren kan optage rigtige slag. Syntetiske
tal er ikke fysisk præcision. Fysiske valideringsgates lukkes ikke.

## Autoriserede filer

- `src/openflight/camera/real_shot_tracking.py` (ny)
- `src/openflight/camera/recording_observations.py` (tilvalg, eksisterende felter urørt)
- `src/openflight/camera/continuous_recording.py` (kort `shot-metadata.json`)
- `src/openflight/camera/continuous_recording_routes.py` (analyse og eksport)
- `scripts/measure-real-shot-tracking.py` (ny)
- `tests/test_real_shot_tracking.py` (ny)
- `ui/electron/backendProcess.js` og `ui/electron/backendProcess.test.js`
  (radarfri `--mock` ved begge startveje; fysisk ELP vælges i desktop-brugerfladen,
  jf. ejerens fejlretningsopgave 4. december 2026)
- `scripts/Record-with-ELP-camera.cmd` og `scripts/build-face-impact-windows.ps1`
  (ELP-launcher i pakken med Python og native kameraunderstøttelse)
- `tests/test_windows_camera_launcher.py` og `tests/windows_packaged_smoke.ps1`
  (komplet pakke, start via ELP-launcheren og verificér inventory-ruten)
- `ui/src/components/RealShotTrackingSummary.tsx` og dens test (nye)
- `ui/src/components/FaceImpactContinuousRecording.tsx` (viser rapporten)
- `docs/governance/ACTIVE_CHANGE_GATE.md`, `DECISION_REGISTER.md`, `HANDOFF.md`
- `docs/evidence/REAL_GOLF_SHOT_TRACKING_I1_REVIEW.md`
- `docs/evidence/REAL_GOLF_SHOT_TRACKING_I1_WINDOWS_TEST.md`
- `docs/evidence/REAL_GOLF_SHOT_TRACKING_I1_METRICS.json`

## Autoriseret funktionel fortsættelse: kontaktpose og kalibrering

Ejerens opgave 4. december 2026 autoriserer image-plane kontaktpose og
kalibreringsfunktion i eksisterende optagelse/replay. Ud over listen ovenfor:
`real_shot_calibration.py`, den eksisterende `camera_setup_routes.py`-routing,
`RealShotCalibration.tsx` og målrettede kalibreringstests. Genbrug den
eksisterende checkerboard-solver. Ejerens efterfølgende 4/5-markøropgave
autoriserer `real_shot_marker_profile.py` og `RealShotClubProfiles.tsx` med
profilbinding til kamera og native optagetilstand og tests af maskering,
tvetydighed og falske reflekser. Ingen kamerastack-, benchmark- eller
fysiske gateændringer. Fysisk slagpunkt tilbageholdes, indtil kamera,
markørbinding, slagflade og uafhængig fysisk kontrol er dokumenteret.

## Fortsættelse autoriseret af ejerens samlede softwareopgave

Godkendt softwarebase for denne fortsættelse: `5b45286725571fb348132918c206983fb0df79d1`.
Omfang: optagebaseret auto-reference, konservativ køllegenkendelse,
spiller-/gæsteprofiler, plan referenceprojektion og særskilt metrisk
review med uafhængigt leveret 3D-evidens. Nye afgrænsede moduler
`real_shot_setup_reference.py`, `real_shot_profile_recognition.py`,
`real_shot_planar_scale.py`, `real_shot_metric.py`, `real_shot_metric_review.py`,
`RealShotMetricReview.tsx` og målrettede tests hører til denne
fortsættelse. Ingen automatisk konvertering af eksisterende 2D-replay til
målt fysisk slagpunkt. Ingen ændring af kameraopstart, benchmark eller
fysiske gates. Gate og draft-PR forbliver åbne.

## Accept

- Før/efter-tal på den samme syntetiske sekvens for detektionsrate ved
  boldnære markører, boldjitter, tidsfejl for afgang, kølleidentitet over
  et hul og antal bekræftede slag.
- Eksisterende afgangs- og markerfelter er uændrede, når det nye tilvalg
  er slået fra.
- Benchmark V1.1-harness og fixture-tests består.
- UI viser billedplanpunktet og påstår ikke millimetre uden en eksplicit
  flademodel. `physically_validated` er false.
- Windows-pakken bygges af det eksisterende workflow
  `face-impact-windows-backend-prototype.yml`. Workflow-filen ændres ikke.

## Målemetode

`uv run python scripts/measure-real-shot-tracking.py --synthetic --out <fil>`
kører legacy-stien og den nye tracker på samme genererede sekvens.
`uv run python scripts/measure-real-shot-tracking.py --recording <mappe>
--out <fil>` gør det samme på en `openflight-continuous-v1`-optagelse.
Sekvensen og enhver optagelse uden uafhængig reference mærkes som
syntetisk eller uverificeret. Sensor-eksponeringstid sættes ikke.

## Stop

- Den private benchmarkpakke ligger hos auditor og må ikke bruges til tuning.
  Benchmark B må aldrig bruges.
- Rapsodo MLM2PRO og ConnectorNext indgår ikke.
- Syntetiske tests er ikke bevis for præcis tracking af virkelige slag.
  Fysiske valideringsgates lukkes ikke på syntetiske data.
- Ingen generel hardening og ingen unødige refaktoreringer.
- Ingen ændring af scoring, labels eller acceptkriterier for Benchmark V1.1.
- Ingen merge, release eller ændring af `main`.
- Stop, hvis en nødvendig ændring ville flytte harness-fixtures eller kræve
  noget uden for filerne ovenfor.

---

# Active Change Gate — Benchmark Harness Integrity (2026-12-03)

The owner authorized this implementation gate on baseline
`362396ce7ac5454963f7f7a879f473cad11c17e8`
(`mdp-v1.2/gates20-21-benchmark-v1.1-tracking`, draft PR #65).
The scope is the private Benchmark V1.1 runner and the offline metadata
field that reports `max_area_px`. Tracking, detection thresholds,
ball-departure behavior, scorer math, labels, and acceptance criteria
stay as they were on that baseline.

The runner in `scripts/check-marker-benchmark-v11.py` now fails closed
before replay when any of these checks fail:

- `--checkout` must be the git worktree root. `git rev-parse HEAD`
  there must equal `--commit`. An unresolved HEAD is rejected.
  Every `GIT_*` variable is removed from the git environment.
  `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL` pointing at the null
  device, and `GIT_TERMINAL_PROMPT=0` are set. Cleanliness uses
  `status --porcelain=v1 -z --untracked-files=all --no-renames` with
  `-c status.showUntrackedFiles=all`, `-c core.excludesFile=`, and
  `-c diff.ignoreSubmodules=none`.
- The transfer archive SHA-256 must equal the pinned package digest.
  The verified digest is written to `manifest.json`.
- Replay reads `tools/PR63_Config.json`. That exact regular file is
  hashed as canonical JSON and must equal the caller-supplied
  `--frozen-config-sha256`. The expected digest is never read from the
  archive. A missing file, symlink, path escape, invalid JSON,
  non-object, wrong hash, root `frozen_config.json`, or any other
  `PR63_Config.json` is rejected. The replay shim checks the same path
  and both digests again immediately before `replay.run`.

`manifest.json` records `frozen_config_path`
(`tools/PR63_Config.json`), `frozen_config_sha256`, and
`frozen_config_raw_sha256` before replay.

Independent QA returned **FAIL** on draft PR #66 at
`bbf86d349e63941c909b43532068bc742fdfb7c8`. Before this corrective
change, 14 new regression tests failed on that SHA: the runner looked
for root `frozen_config.json` and accepted a package whose replay file
differed, and `git status --porcelain` honored repo-local
`status.showUntrackedFiles=no` plus `GIT_CONFIG_GLOBAL`,
`GIT_CONFIG_COUNT`, and `GIT_CONFIG_PARAMETERS`. The same tests pass
after this change.

Audit #2 then returned **FAIL** at
`aa91e407c0ce9c2c5bdff8a3622fdc28cf96cb1b`. Before the Round 3 change,
six regression tests failed on that SHA: `--assume-unchanged` and
`--skip-worktree` edits were invisible to status, a symlink checkout
was accepted, duplicate zip members were extracted, rewriting the
transfer path between the hash and `ZipFile` changed the extracted
config, and `python -I` still imported the environment's `openflight`
instead of a verified snapshot. Those tests pass after this change.

Round 3 keeps the earlier checks and adds a chain of custody. The
runner resolves `<commit>^{tree}`, rejects assume-unchanged and
skip-worktree index tags from `git ls-files -v`, and rejects a symlink
in the checkout path. Replay uses `python -I` with `PYTHON*` and `GIT_*`
removed, a private cwd, and a post-import check that `openflight.__file__`
stays inside the snapshot.

Audit #3 returned **FAIL** at
`d4ade130ddd4c8b281c0d77e77ec8d1c4e3dded3` because `git archive` rejected
the repository's 16 committed symlinks and could apply export attributes
or replace refs. Round 4 materializes the tree with
`git ls-tree` and `git cat-file --batch` under `--no-replace-objects`.
Every path, mode, and blob id is checked against the commit. A committed
symlink is kept only when its blob is the relative target, the target
stays inside the snapshot, and a link on `src/` cannot point outside
`src/` or at a path absent from the commit. `manifest.json` records
`snapshot_object_format`, `snapshot_file_count`, `snapshot_symlink_count`,
and `snapshot_manifest_sha256` over the sorted path, mode, and blob id
list. The replay shim accepts `CONFIG_PATH` as the verified file and
`PR63_CONFIG` as the dict loaded from that file. Passing the dict to
`Path()` was the startup failure for an adapter that follows that
contract. A link under `src/` whose target is missing from the commit
is rejected. `.claude/skills/react-best-practices` points at
`.agents/skills/react-best-practices`, which is not in the tree. That
link stays because it is outside `src/` and outside the replay import
path, so it cannot supply executed code. A synthetic package exercised
the real `analyze_recording` and `marker_tracking_benchmark.score`
through `tools/replay_pr63_transfer.py` and the runner shim. That
synthetic result is not a score of the private Benchmark V1.1 package.
The original package outcome remains unknown.

Audit #4 returned the two remaining integration failures at
`1dc7e7f3021af7265d0b622f77998b2a3cfe81bc`. Before Round 5, validator,
scorer, and comparator stopped with `No module named 'transfer_input'`,
and replay stopped with `replay config path mismatch` for an adapter
that only sets `CONFIG_FILE`. Round 5 keeps `python -I`. The launcher
inserts the verified snapshot `src/` first and the unpacked `tools/`
directory second, so sibling imports resolve from the verified package
and project modules still come from the snapshot. The shim accepts
`CONFIG_FILE` when `CONFIG_PATH` is absent, hashes the file it actually
reads, and, when the snapshot has no `.git`, passes pins built from
the commit's blob bytes. It does not import `openflight` before
`run`. The separate runtime probe is unchanged. A passing synthetic
fixture does not approve the private package or close this gate.

Audit #5 at `54bb2c8e14cd2e83b3ca86e858dba0ba0ad2960c` rejected replay
because `snapshot_pins.json` contained every direct `src/openflight/camera/*.py`
name. The adapter compares that object for exact equality with its
seven modules. Round 6 keeps full tree materialization and blob
verification, and writes pins only for `ball_contour_extraction.py`,
`ball_contour_quality.py`, `continuous_recording.py`,
`experimental_face_markers.py`, `offline_marker_tracking.py`,
`recording_observations.py`, and `windows_media_foundation.py`.
Each value is the SHA-256 of that commit blob's raw bytes. A missing
one of those seven fails closed. Extra tracked camera files stay in
the snapshot and stay out of the pin file.

Trust boundary: the caller-supplied `--commit` and
`--frozen-config-sha256`, the Git object store, the `git` binary, and
the Python interpreter with its venv site-packages are trusted inputs.
The working tree, `PYTHONPATH`, user site-packages, and the original
zip path after the staged handle is open are not.

Remaining limitations: `--untracked-files=all` still omits paths
matched by a tracked `.gitignore` or by `.git/info/exclude`. Paths
outside `--checkout` are not inspected. The operating system, kernel,
and root user are outside this control. A tracked `.gitignore` cannot
hide the committed bytes that `git archive` exports.

`marker_tracking.max_area_px` now reports the cap extraction already
uses, `min(marker_max_area, max(32, minimum_area - 1))`. Weak-candidate
search still receives the requested maximum. No threshold moved.

`marker_tracking_benchmark.score` still evaluates identity on the 3 px
association regardless of the tighter reported centroid tolerances.
A regression test documents that defect. This gate does not fix it.
Private benchmark inputs were not committed, and benchmark outcomes
remain unknown.

This section is the original open-gate text. The gate was closed on
4 December 2026 at 11:58 CET. See the closure record at the top of this
file. It did not close Gates 20–21 or authorize a merge to `main`.

---

# Active Change Gate — continuous diagnostic recordings (2026-12-03)

The owner explicitly approved a versioned continuous recording extension
after draft PR #56 at `691c4f3daa5e490217d32bac2038be6a1aba524b`.
This authorizes bounded disk writing, recovery, indexed replay and diagnostic
export through the existing Windows capture owner and archive location.
Preserve existing manual ZIPs, sensor uncertainty and measurement rejection.
MDP V1.2 already covers acquisition, replay and storage under Gates 15, 26
and 28. This implementation-level approval does not amend the MDP or close
any gate. Physical validation and production tracking remain subject to
their existing gate criteria.

The later product-owner storage amendment is recorded in Project Law §11A
and the decision register. Default results-only persistence is a future
Normal Mode requirement. This gate still covers continuous diagnostic
recording, indexed replay and diagnostic export.

---

# Active Change Gate — native Media Foundation diagnostics (2026-11-25)

The project owner explicitly approved one native Windows Media Foundation
provider behind the existing camera owner and opt-in physical diagnostic
preview, controls, manual recording and lossless export for ELP OV9281,
including calibration, club and landmark material. The verified baseline is
draft PR #51 at `b8f54dddbc75d9624a1a4fccc4dcfbe03c801df5`.
This is a bounded Gates 25–28 implementation under Project Law V1 and MDP V1.2.
Require exact symbolic-link activation, handle continuity, no index fallback,
same-SHA Windows packaging and retained measurement rejection. Physical
measurement publication, estimator changes, gate closure, merge and release
remain outside this authority. See the [decision register](DECISION_REGISTER.md)
and [verification evidence](../evidence/MDP_V1_2_GATES25_28_MEDIA_FOUNDATION.md).

---

# Active software completion and camera readiness (2026-11-13)

The user authorized software-only implementation for Gates 20–28 on draft PR #45. The audited starting HEAD was `7624ccdd6ed8a89297fe9ec48dd7e0971c5e4b3a` with all nine latest workflows green. Exercise the existing single-camera buffer, trigger, marker and calibrated geometry chain with synthetic input, and verify the packaged Windows application. Keep physical acquisition and formal Gate closure pending. Review the [Gate evidence](MDP_V1_2_PHASE5_SOFTWARE_ACCEPTANCE_GAP_AUDIT.md).

---

# Active software foundation — Gates 20–24 and 26–28 (2026-11-12)

The user authorized software-only work on repeated synthetic shots, history, statistics, export, Windows lifecycle and USB capture interfaces on draft PR #45. The audited starting HEAD was `91a99d08fb7deacdde8f84f9ff8e0fef3d9b9ce4`; all nine latest workflows passed. Keep the six-panel dashboard and the existing single camera owner. The [acceptance review](MDP_V1_2_PHASE5_SOFTWARE_ACCEPTANCE_GAP_AUDIT.md) records the remaining work per Gate. Formal closure requires separate approval.

---

# Active Windows lifecycle repair — Gates 26–28 (2026-11-12)

- The user authorized repair of the Windows portable backend connection and both shutdown paths after a desktop test, plus startup, disconnect, restart, persistence and export verification on draft PR #45.
- Baseline `e9c24fe1e05a61920da2f003c91d375039e791be` passed all nine latest workflows. Keep the six-panel dashboard layout. Use the existing mock backend and SQLite archive for the regression checks.
- Verify the packaged application exits after both UI confirmation and native window close, the owned backend and port 8080 are released, and saved accepted and rejected evidence can be reopened and exported after graceful close and forced backend loss.
- Physical ELP validation is deferred. Gates remain open and no merge, release, upstream change or ConnectorNext change is authorized.

---

# Active Gates 27–28 software scope — session analysis (2026-11-12)

- Authorization: user requested autonomous implementation of archived-shot statistics, session and club filtering, diagnostics, Gate 20–24 and 26 evidence review, and Windows restart/export verification on draft PR #45.
- Baseline: `6bc11e2b799b2121b21b84a305cc2db87e9b904a` on `mdp-v1.2/phase5-gates20-24-parallel`. All nine latest GitHub workflows passed.
- Scope: synthetic fixture and archive analysis, existing offline dashboard review, JSON export, corresponding tests, and portable EXE smoke. Acceptance evidence includes per-club counts, means and spread, diagnostic rejection of incomplete records, and restart followed by export using the embedded mock backend.
- Stop before physical ELP testing, upstream or ConnectorNext changes, merges, releases or formal Gate closure. The [software evidence review](MDP_V1_2_PHASE5_SOFTWARE_ACCEPTANCE_GAP_AUDIT.md) records current gaps.

---

# Active Gate 26 software scope — synthetic session history (2026-11-12)

- Authorization: user requested autonomous implementation of persistent Face Impact shots, session history, provenance, export and hardware-free integration tests after auditing PR #45.
- Repository baseline: `c55d92acf76172995d2cbf1f8e32aea0ed9e4d36` on `mdp-v1.2/phase5-gates20-24-parallel`. All nine latest workflows passed on that SHA. Work continues on draft PR #45.
- Scope: existing synthetic capture/replay path, local Python session archive and read/export routes, offline React review, matching tests, and mock Windows EXE verification. Acceptance for this software batch requires saving accepted and rejected results with provenance, reopening and exporting them, and restoring a result after a packaged mock backend restart.
- Physical capture, physical accuracy and broader Gate acceptance remain pending. Preserve the existing camera owner and Project Law boundaries for upstream, ConnectorNext, merges and releases.

---

# USER-APPROVED TECHNICAL CLOSEOUT — GATE 14/15 INTEGRATION (2026-11-11)

The user explicitly approved technical closeout of the Gate 14/15 integration after reviewing the exact-SHA automated CI evidence for code commit `1420b782aa742ee3ebeb531bcb19707b617da0a5`.

- Integration branch: `mdp-v1.2/phase3-gate14-15-integration`; draft PR #42; base `mdp-v1.2/phase3-gate15-trigger-replay`.
- On the approved code SHA, Windows USB camera, Tests, Pylint, UI and the latest PR Checks workflow succeeded. An earlier PR Checks failure was superseded by a successful rerun after the PR title/body were corrected.
- Integration differs from Gate 15 by two commits affecting only `tests/test_windows_usb_camera.py`: Gate 14 restart/stale-frame/reset/waiter regressions are tested alongside Gate 15 shot/session and replay behavior. No production source change in the integration PR.
- Technical closeout is **not** a merge, physical ELP OV9281 validation, calibrated impact measurement, packaging verification, release, or authorization for Gate 16.
- PRs #40, #41 and #42 remain unmerged; existing screenshot deferrals on earlier PRs remain deferred, not waived.
- This governance-only commit changes integration HEAD; its CI is separate from the approved code SHA and must be verified before making claims about the new HEAD.

---

# USER-APPROVED TECHNICAL CLOSEOUT — PHASE 3 GATES 14 AND 15 (2026-11-11)

The user explicitly approved technical closeout of **both Gate 14 and Gate 15** in the current conversation after the assistant presented same-SHA CI results. This approval is for technical software acceptance only and is **not** permission to merge, release, perform physical camera tests, integrate the sibling branches, or start Gate 16.

- Gate 14: branch `mdp-v1.2/phase3-gate14-stable-frame-buffer`, PR #40, accepted code SHA `091e48d9f52af843d1f239ab1cfcf7fe0fa1ce38`.
- Gate 15: branch `mdp-v1.2/phase3-gate15-trigger-replay`, PR #41, accepted code SHA `de81bc7e89ba73563f9bbf796ab7e48ba2dbe92e`.
- At those exact SHAs, all reported technical CI workflows succeeded: Windows USB camera, foundation, Pylint, Tests, UI, Documentation.
- `PR Checks` failed because the screenshot-in-PR-description requirement remains **deferred, not waived**. Do not bypass or mark it passed.
- The two PRs are separate siblings based on Gate 13; their combined code has **not** been integrated or jointly verified. Physical ELP OV9281 acquisition, timing/accuracy, impact localization, and backend-in-EXE packaging remain unverified.
- This documentation-only commit changes the branch HEAD. The CI evidence above belongs to the explicitly named accepted **code SHAs**, not automatically to the new documentation HEAD. Verify any newly triggered CI independently.
- Next permitted actions: read-only integration planning, evidence and handoff preparation; **no Gate 16 implementation without explicit user approval**.

---

# CURRENT APPROVAL — PHASE 3 GATES 14 AND 15 (2026-11-10)

User explicitly approved implementation of **both Gate 14 and Gate 15 in parallel**, with separate branches, automated hardware-free tests, no physical ELP test, no merge and no release. Gate 13 was user-technically-closed on `b4843c71b326a0c6adb02127d974756bdfec70b7`; latest Gate 13 governance HEAD `246d167a1552ac94013aa46fcd1f13de5c9289f8` passed all technical checks. Screenshot-in-PR-description remains deferred, not waived; check fails.

**This branch is Gate 15**, `mdp-v1.2/phase3-gate15-trigger-replay`, draft PR #41, stacked on Gate 13 draft PR #39. Latest code SHA before governance update: `0731ec108df911672b0d5be825857bf25c21887a`; exact-HEAD CI must be checked again after documentation changes. The other Gate is developed on its separate branch. Do not merge these branches automatically or claim they are integrated.

Gate 14: preserve one camera reader and shared ring; prevent stale frames on restart and preview blocking; hardware-free lifecycle tests. Gate 15: reuse ring to establish trigger, pre/post frame capture and replay contract; no invented automatic impact detector or real measurement. No Gate 16 authorization.

---

# GATE 13 TECHNICALLY CLOSED BY USER — 2026-11-10

Under Project Law V1 and Master Development Plan V1.2, the user explicitly approved **technical closeout of Phase 3 Gate 13** after all technical CI checks passed on exact SHA `b4843c71b326a0c6adb02127d974756bdfec70b7`.

This is a **technical-only** closeout. The screenshot-in-PR-description requirement is **deferred, not waived or passed**; the corresponding check remains failed. No physical ELP camera test, calibration, real impact measurements or end-to-end Electron/Python integration has been verified. Draft PR #39 remains open and unmerged. No merge or release authorized.

**No active authorization to implement Gate 14.** Next action: read-only Gate 14 planning and request separate explicit Gate approval. Reverify exact-SHA CI on the governance-update HEAD.

---

# CURRENT AUTHORIZATION — PHASE 3 GATE 13 (2026-11-10)

Master Development Plan V1.2 / Project Law V1. User explicitly approved Gate 13 camera-preview integration and simulated tests. Branch `mdp-v1.2/phase3-gate13-camera-preview`, draft unmerged PR #39, stacked on technically closed Gate 12 / draft PR #38.

**Technical acceptance evidence:** all technical checks succeeded at exact code SHA `fd49b99167923f066af49877fa18ea4779dea2e5` (Python 3.10–3.12, Windows diagnostics, Playwright E2E, UI unit, build, lint, formatting, Pylint). PR description completeness failed solely because screenshot requirement is deferred, **not waived**. New documentation HEAD needs its own CI check.

Implemented: existing status endpoint and buffered JPEG preview, offline/disabled/error states, single camera reader preserved, truthful non-measurement header, simulated E2E tests. Preview is periodically refreshed JPEG, not proven live video. Electron EXE is UI-only; no Python backend bundled; no physical ELP test or calibrated impact measurements.

**Gate 13 remains OPEN pending explicit user technical closeout.** Do not merge, release, run physical hardware tests, or implement Gate 14 without separate approval. The older sections below are historical.

---

# OPENFLIGHT FACE IMPACT — ACTIVE CHANGE GATE

Plan: Master Development Plan V1.2; Project Law V1.

## CURRENT ACTIVE AUTHORIZATION — PHASE 3 GATE 13 (2026-11-10)

User explicitly approved Gate 13: connect the six-panel Camera Preview to existing `/api/camera/preview.jpg`, report actual backend camera state from `/api/camera/usb/status`, preserve the existing single-owner reader and buffered JPEG, show offline backend honestly, and add simulated camera integration tests.

Branch: `mdp-v1.2/phase3-gate13-camera-preview`. Draft stacked PR #39, based on user-technically-closed Gate 12 SHA `fa142ca893a375f9c45a3ef8d962296f92b460dc`; PR #38 remains unmerged.

On exact code SHA `db67c925e3a6cd1ded4dfffb70c53b6ca26ce872`, UI build, lint, format, Playwright E2E, Python 3.10–3.12, Pylint and other technical checks passed. The PR screenshot-description requirement remains user-deferred, **not waived or passed**. Later documentation commits require new exact-HEAD CI verification.

Scope boundaries: no new camera capture loop, physical ELP test, merge, release or Gate 14 implementation without separate approval. Python backend is not bundled in portable Electron EXE. No calibrated impact measurements or real camera verification. Gate 13 is **open** pending remaining work and explicit closeout.

---

# OPENFLIGHT FACE IMPACT — ACTIVE CHANGE GATE

Plan: Master Development Plan V1.2; Project Law V1.

## CURRENT ACTIVE AUTHORIZATION — PHASE 3 GATE 12 (2026-11-10)

User explicitly approved Gate 12 scoped development under Project Law V1: single-owner Windows ELP USB camera architecture inventory, existing Python/React API contracts, camera lifecycle/status, and hardware-free tests. No Gate 13 implementation, physical testing, merges or releases authorized. Branch `mdp-v1.2/phase3-gate12-camera-architecture`, draft PR #38, based on Phase 2 technical closeout `79549289b7de332a3752f90911850346bcd9fcf0`.

Gate 12 source/acceptance: `MDP_V1_2_PHASE3_GATE12_ARCHITECTURE.md`. Two hardware-free ownership/retry tests added. All technical checks passed on `651e54f76f1a5e6ddb78c82a4cb6d4e1bbf49449`; screenshot-in-PR-description check failed and remains user-deferred, not waived. Newer documentation commits require exact-HEAD verification. Gate 12 remains open pending closeout; Gate 13 is not authorized.

The Phase 2 authorization below is historical, not the current active gate.

---

**2026-11-10 user-approved scoped authorization:** complete remaining Phase 2 Gates 09–11 consecutively, then fix GitHub CI findings. This supersedes the prior per-Gate pause requirement **only for Gates 09–11**. No merges, releases, physical tests, or work outside Phase 2 without separate authorization.

- Gate 09: implemented deterministic local simulated shots, session statistics, distribution and E2E. All technical checks passed on `2bb8e76271ef4bef217edfab9b92f8c110db5e94`; newer HEAD must be reverified. Closeout proposal: `MDP_V1_2_PHASE2_GATE09_CLOSEOUT.md`.
- Gate 10: Windows double-click EXE packaging and honest offline/demo limitations. May add packaging scripts, targeted tests, and on-demand Windows CI artifact builds; **do not publish a release**.
- Gate 11: visual and functional acceptance evidence including navigation, demo lifecycle, packaging smoke checks and known limitations. No physical hardware test.
- Current working branch: `mdp-v1.2/phase2-gate09-demo-mode`; draft PR #37 stacked on Gate08, no merges.
- Screenshot in PR description remains user-deferred, **not waived or satisfied**. Never bypass required check.
- Protect existing six-panel UI and measurement provenance. No real ELP capture or measurement claims.
- Keep `docs/governance/HANDOFF.md` up to date and minimize CI costs by batching.

## Prior gates
Gate 07 closed by user; Gate 08 closed by user on `5c71d6a5c599a7fde17bbfc34bbc834160666e70`. Gate 09 was opened explicitly, and the new bundled authorization covers Gates 09–11.

## 2026-12-03 — Offline recording observations

The owner instructed offline ball and marker development after the
continuous recording extension. This iteration applies Gates 20 and 21
to checksum-verified replay data in the existing diagnostics surface.
The scope covers image-plane candidates, uncertainty, temporal diagnostics
and local report export. Physical calibration, labelled marker tracking,
pose, contact, automatic trigger, real-time capture changes and normal-mode
measurement publishing remain subject to their own evidence and gate
criteria. No gate is closed.

## 2026-12-03 — Gates 20–21 offline marker tracking

The owner expanded the PR #62 offline scope at baseline
`f60985ca4713178310ecbe67353a97d085891a21`. Gates 20–21 now authorize
geometric image-plane matching, individual temporal tracking, occlusion,
reacquisition, uncertainty, replay and benchmarks. Use recording-local IDs
until a revisioned, verifiable labelled reference exists. This authority
covers offline software and fixture tests. No gate is closed. Metric pose,
physical contact, measurement publication and production activation remain
separate decisions.

## Live camera control continuation

Owner task 2026-12-04 authorizes extending the existing Media Foundation
owner with driver-discovered controls, live adjustment and readback,
preview-only image analysis, and continuous shot triggering. The reader,
native mode selector and ELP desktop launch path remain in place. Allowed
scope: native camera bridge, Windows USB reader, existing local setup and
preview routes, camera setup and preview UI, and their targeted tests.
No benchmark, independent tracking thresholds, or physical-gate changes.

## Automatic live registration and persistent contact reviews

The owner requests live auto-rearm and persistent reviews per player and club.
Scope: existing camera recording routes, bounded live observer, existing Face
Impact session archive, contact-review and recording UI and targeted tests.
Project Law §11A applies: normal mode keeps raw frames in RAM only; diagnostic
capture is still explicit. Live physical values are withheld pending qualified
camera, club and ball evidence. Archive metadata remains distinct from private
benchmark data. No physical gate change.

## Software-only continuation: camera recovery and image quality

The owner's follow-up after PR #71 prioritizes software and defers all physical
tests. Existing camera setup, exact-device recovery, driver discovery, raw-frame
diagnostics and filter profile UI plus focused tests are in scope. No automatic
change to camera settings or tracking thresholds based on unqualified imagery.
No private benchmark tuning and no physical scope or gate closure.

## Software-only continuation: observation-bound multi-view candidate

The owner authorizes quality-controlled multi-view software and explicitly
postpones physical tests. Scope: a separate checkerboard-registered marker
candidate, its read-only recording route, UI review/export and synthetic
tests. The marker layout is not a calibrated face surface. No production
activation, physical-impact claim, benchmark tuning, or physical gate change.

## Software-only continuation: select a club before capture

The owner requests live recognition and profile selection without replay.
Scope: snapshot the existing capture ring without media retention, reuse the
existing conservative setup/reference matcher, expose a compatible bag in
the current UI, and software-test stale, repeated and ambiguous evidence.
No threshold, physical gate or benchmark changes.

## Software-only continuation: annotate calibration views in the UI

The owner continues software development and defers physical tests. Scope:
detect checkerboard corners in existing hash-verified recording frames,
require operator confirmation of the physical board axes and visible dot
labels, and pass fit and held-out views to the existing multi-view tool.
No new physical claim, benchmark changes, camera capture change, or merge.

## Autonomous full software: Vision Engine milestone

By the owner's consolidated instruction, stage 1 may extend the existing
local preview review and camera preset UI, the bounded read-only ring
snapshot and focused software tests. Review remains diagnostic; no
automatic driver or production threshold write, camera-mode change,
physical gate closure, benchmark tuning, new media retention or merge.

## Autonomous full software: Automatic Calibration Engine milestone

The owner's consolidated instruction authorizes bounded checkerboard
selection, existing candidate fit and held-out checks, in-session reuse
on the same camera/mode, the guided replay UI and synthetic tests.
No invented scale, permanent face/impact acceptance, physical testing,
benchmark change or merge.

## Autonomous full software: optional Club Engine foundation

Scope from the owner: local static triangle mesh import and synthetic
software tests; independently checked explicit metric spans, named face
axes, held-out planar and two-radius candidates. No imported geometry
becomes a physical measurement model. No real scans, capture, profile-storage
or UI changes are part of this foundation.

## Autonomous full software: review board-registered marker matches

The owner's consolidated full-software instruction authorizes optical marker
matching in the existing replay calibration UI. Base: Club Engine foundation
`1c2650ed55fc8cc558e9d7970b6b17ff31c6e5ea` (draft #79).
Allowed: protected recording-analysis action, raw-luma candidate selection,
board-relative association, separate suggestions, click correction, evidence
and focused software tests. Acceptance: match only verified target pixels
with a compatible separately checked seed; abstain on missing/competing dots;
never accept model-assisted views as independent held-out inputs in this
review. Stop short of physical qualification, automatic initial seed
creation, production threshold changes, benchmark changes and merge.

## Autonomous full software: full-archive calibrated-estimate analytics

The owner requests statistics across the entire filtered archive, not the
current page. Scope: existing archive read path, protected desktop history
action, current history review and synthetic tests. Acceptance: all
matching rows counted, ineligible/withheld/repeated evidence distinguished,
incompatible calibrations and geometry separate, no archive writes, and
conditional estimates never passed off as physical measurements. No changes
to capture, tracking, benchmark infrastructure, stored data or physical gates.

## Autonomous full software: optional local Club Studio preview

The owner authorizes an optional workspace for synthetic and local club
models. Scope: static mesh upload inside existing local setup controls,
read-only in-memory inspection, native-scale metadata, visual point
selection, synthetic evidence and UI tests. Acceptance: supported local
geometry opens with its exact source digest, unsupported input leaves
no prior mesh shown as the replacement, the collapsed Studio leaves
camera-only operation unchanged, and picks never enter metric evidence.
No camera changes, mesh registration, automatic loading, data persistence,
physical measurement, benchmark change, merge or release.

## Autonomous full software: suggest identities before the first marker fit

Owner-authorized calibration continuation on draft #82 at
`9d7d9082c6b6821a36071b64f4533af82725386a`. Scope: replay-only
fit suggestions from one explicit four- or five-dot anchor, two to eight
other confirmed board views, protected analysis and the existing click
editor. Acceptance: distinct verified luma and board parallax, abstention
on ambiguity, separate manual conclusions and independent held-out
assessment. Do not fit, manufacture withheld coordinates, write recordings,
promote profile geometry to measurements, change live tracking, tune private
benchmarks, close physical gates, or merge.

## Autonomous full software: annotate an optional Studio model

Owner-authorized 3D software continuation: mark and review four or five
individual dot positions and named face landmarks in the existing in-memory
Studio. Only verified picked triangle points in source coordinates may be
shown; replacing the source clears prior notes. Reduced previews cannot
supply exact points. No registration, metric face inference, profile save,
physical evidence, camera changes or merge.

## Autonomous full software: exercise calibrated contact and explain live abstention

Owner authorizes a recorded synthetic end-to-end contact regression and
transparent live diagnostics. Scope: normal live outcome's withholding
reason and tests for the existing evidence-bound recorded review and
archive. Accept known inputs on plane and curved synthetic faces; refuse
inadequate evidence and retain null metric values in live recording. No
capture, timing, threshold, solver, reference data, measurement activation,
physical gate or merge.

## Autonomous full software: attach reviewed marker geometry to a saved club

Owner-authorized calibration continuation on draft #85 at
`851582f06366b9612e86811d105a239e8e513f84`. Scope: an optional detached
marker review on a named club, exact camera mode, source optics bytes,
ordered reference, explicit dot labels and fit/held-out consistency.
Acceptance: compatibility status and stale detection without rewriting the
existing optics file; tracker and metric payloads never include the review.
No physical qualification or automated correspondence, no benchmark or
capture changes, and no merge.

## Autonomous full software: portable profile backup and additive restore

The owner authorizes inactive and camera-connected access to a local
versioned named-player and club-reference backup. Scope: export of
profile names, exact camera mode and ordered 2D points, preview and
explicit additive restore in the existing profile store. Existing
calibration, marker review, IDs and entries are never replaced. Exclude
guest and active state, calibration and history evidence, media, tracking,
benchmarks, physical validation and merge.

## Autonomous full software: review an optional Studio model's scale

The owner authorizes testing whether a local mesh and two independently
entered physical reference distances agree at specific picked landmark
pairs. Scope: transient source-space picks on an unreduced mesh, explicit
millimetre values and discrepancy limit, existing scale math, visual
review on the current file. Do not infer alignment, face scale precision,
physical validity, measurement readiness, or persistent calibration.
No camera, benchmark, release or merge changes.

## Autonomous full software: review a Studio face candidate

The owner authorizes transient explicit face axes and planar or curved
surface review on an optional imported club mesh. Scope: existing verified
mesh picks and two independently entered span readings, specified toe, top
and outward directions, distinct fit and held-out mesh points, reuse of the
existing surface solver and synthetic software evidence. No camera
registration, automatic face recognition, calibration attachment, metric
activation, benchmark changes, physical tests, release or merge.

## Autonomous full software: inspect two saved optical rim candidates

The owner authorizes review-only diagnostics on a saved adjacent frame pair
using exact recorded mode, distinct verified payloads and luminance rasters,
separately supplied ball regions and an independent expected radius range.
Scope: raster overlays, reasons for withholding and synthetic regression
coverage. No change to live acquisition, ball-departure or tracking decisions,
recordings, metric eligibility, benchmark data, physical gates or release.

## Autonomous full software: review and restore excluded automatic outcomes

The owner authorizes a separate excluded-only page in automatic shot
history using the canonical local archive and existing reversible false
registration marker. Scope includes filter, pagination, durable review
after restart, explicit restore, and synthetic tests. Normal history and
metric statistics keep excluding these registrations. No new store, hard
deletion, camera/capture changes, benchmark changes, physical tests, release
or merge.

## Autonomous full software: jump to existing Face Impact tools

The owner authorizes dashboard navigation to the existing camera setup,
live training and replay, Club Studio, automatic shot history, and metric
review. Open the corresponding disclosure and transfer keyboard focus
without leaving the dashboard, recreating components, resetting live state,
or changing camera acquisition or measurement rules. Scope is the existing
dashboard UI, synthetic browser coverage and documentation only. No legacy
view rewrites, duplicate views, benchmark changes, physical tests or merge.

## Autonomous full software: transfer automatic history metadata

The owner authorizes operator-initiated export of one selected local
automatic-shot session, explicit preview and additive restore of supported
metadata, and reopening imports in the existing archive. V1 includes
withheld outcome metadata only, retaining original IDs and exclusion state
without changing a local outcome or storing media or calibrated coordinates.
Imported metadata uses a separate evidence kind inside the same archive and
never participates in normal history, restore actions, or physical metrics.
No capture, benchmark, physical gate, merge or release changes.

## Autonomous full software: select diagnostic ball areas on original frames

The owner authorizes graphical and keyboard-editable region selection for
the existing saved-pair optical review. Reuse the unaltered replay image,
native pixel coordinates, declared mode and frame digests; invalidate the
selection on changing frames. Keep explicitly supplied independent radius
and clipping information. This is only UI preparation of existing review
inputs. No tracking, observation qualification, physical metrics,
camera, recording, benchmark, release or merge changes.

## Autonomous full software: review a candidate striking-face outline

The owner authorizes a transient visible perimeter and centre check on the
current optional Studio mesh, using its exact preview source identifier,
existing reviewed axes and scale, and disjoint fit and held-out samples.
Check manually picked convex bounds and return projected model chords
only. No scan accuracy claim, persistent measurement model, automatic
face activation, change to camera-only workflows, physical tests, benchmarks,
release or merge.

## Autonomous full software: review an annotated planar contact pair

The owner authorizes an in-app bridge from compatible independent camera
optics, an independently measured planar face and original two-frame
annotations to the existing contact review. Base: draft #95 at
`552954c73df4c6021fd1f0b64bbd186daeb85aed`. Scope: existing replay UI
and protected continuous-recording route, a non-saving evidence assembler,
focused synthetic tests and review evidence. Bind the exact adjacent
distinct frames and mode, separate manual observations from model outputs,
and require the evidence needed by the existing metric solver. Refuse
insufficient data and leave archive, capture, tracking, solver,
benchmark data, physical gates, merge and release unchanged.

## Autonomous full software: verify the continuous training flow in Chromium

The owner authorizes a test-only flow across the existing simulated camera
adapter, actual loopback Flask routes, UI and isolated SQLite archive.
Base: draft #96 at `616e805e985756d845e578acdd4cdcb79b43cd58`. Scope:
USB fixture server, its existing browser lane, a synthetic training spec
and evidence. Verify player and club setup, recognition from visible dots,
two shots after one activation, rearming and reopening history without
saved media or unsupported metric values. No product, benchmark, device,
physical acceptance, merge or release change.

## Autonomous full software: reuse a saved club's optics for guided replay

The owner authorizes continuing guided planar replay from the existing
named club profile after restart. Base: draft #97 at
`132cb6e136b71a9c974b2598b5667c420a9d2498`. Scope: recording/profile UI,
compatible optics selection, replay review state, and synthetic regression
evidence. Accept only the separate recording's camera and exact native mode;
retain the existing backend validation and send saved optics unchanged.
A switch invalidates draft observations and estimates. Do not import sole
marker or face geometry into the solver, alter tracking or capture, save
measurements, change benchmarks, close a physical gate, merge or release.

## Autonomous full software: exercise the complete guided calibration review

The owner authorizes integration testing of the existing workflow from
separate synthetic checkerboard and shot recordings through actual Flask
optics fitting, a saved club profile, original-image clicks and the existing
planar contact solver. Base: draft #98 at
`53027f15bd7ed7ee6835cc801c147968af07499c`. Scope: synthetic fixture,
existing USB browser lane, software-only assertions and evidence. The
generated recordings and known contact geometry are test-only. No product
algorithm, tracking, benchmark, release or physical validation change.

## Autonomous full software: guide measured curved-face contact review

The owner authorizes extending the existing guided saved-recording review
to driver and wood faces with independently supplied face-local XYZ dots,
outline, bulge and roll. Base: draft #99 at
`c2c4b06bd78fd18b7426f9cfb4a576e369220a59`. Scope: existing draft evidence
assembler, guided UI and synthetic tests. Reuse existing calibrated solver
and curvature validation, preserve planar review and actual observed pixels,
withhold unsupported estimates. No automatic model promotion, new physical
evidence, history write, capture/tracking or benchmarks, merge or release.

## Autonomous full software: prepare calibrated live contact evidence

The owner renewed authorization for continuous functional development
after draft #100. Base: `d5080cc42a884de35f7773b33101947ad0a73055`.
This stage prepares ordered measured marker binding with saved native-mode
camera optics, and independent automatic support for an original-frame
optical ball boundary. Keep geometry and inferred values separate;
reject incompatible reference, ambiguous pose, blur, clipping and merging.
Use generated cases and existing code; do not activate unqualified metric
results, change acquisition or benchmarks, save camera pixels, test hardware,
release or merge.

This stage also wires the qualified software estimate into the existing
live worker, single automatic outcome row, face diagram and separately
grouped estimate heatmaps. Native optical identity is not assumed:
estimates require a confirmed stationary lock and two distinct adjacent
images with directly detected ball positions, multiple threshold support,
four strong assigned dots at both endpoints, and one supported approaching
crossing. Run with independently entered geometry once per setup; do not
save pixels or include software estimates in physical statistics.

## Desktop workspace modernization

The owner requests a single side navigation and dedicated desktop pages,
without disrupting training. Base: draft #101 at
`03b6c5f4624b476961e8b2f86b7913594c41785e`. Scope: desktop React/Electron
presentation, existing camera/recording/profile/history render groups,
navigation and packaged smoke tests, and Windows test packaging. Keep one
mounted controller per camera, recording and live session. Page changes
must not call stop/reconnect, change the selected club/player, or clear a
session. Keep existing controls reachable and preserve the non-desktop
kiosk path. No backend, algorithm, benchmark, physical-test, release or
merge change.

## Master Development Programme V3.0: focused practice workspace

The owner supersedes overlapping earlier product requirements. Base:
draft #102, `5bca85164710897626224f05600de0b426710a34`. Begin with
six desktop groups, a light Live measurement surface, and separation of
club illustration from calibrated geometry. Existing camera, live,
recording, profile and archive owners stay mounted. Launcher-specific
metrics leave the desktop presentation only; keep kiosk functionality,
data, and access to required diagnostics, profiles, and replay.
Use original assets; no copying third-party appearance assets, altered
numbers, capture, benchmark or physical-test changes. Follow-on
orthogonal heatmap and synthetic ground/low-point work remains subject
to separate recorded evidence and stacked draft scopes. No merge or release.

## Owner-authorized calibration continuation: static two-camera review

The owner's calibration brief requests an optional overhead view for static
geometry without changing the ELP's role in golf tracking. Base: draft #239
at `c94045e39c8378ab910553e0aa805e162e81eb62`. This step adds only an offline
checkerboard review service, its local portable route, tests and a usage note.
Each camera uses independently reviewed optics from an exact matching mode.
The pair fit needs varied stationary board orientations and independent checks;
the saved frame payloads are hash-verified and no result is persisted. New
inputs must be distinct, use the same measured pitch and confirm the same
marked start corner and axes. No camera switching or acquisition changes,
live fusion, timing claims, physical test, benchmark change, merge or release.

### Static camera review desktop continuation

Base: draft #240, `1240aa46d080f390fc793787f1c63707725869c7`. Reuse the
desktop calibration and saved recording views to collect static pairs and
review holdout quality without file handling. Optics and reviewed pairs are
session-only, not a live calibration; the panel does not start, stop, switch
or restore any camera, alter existing profiles or save a measurement.

### Club Studio: preserve the physical handedness of a scan candidate

Base: draft #241, `35e62e7bef849376d979ec21f70e099324caf404`. Reproduce the
known physical-axis issue on a synthetic right-handed Club Studio surface,
which is separate from the live reference solver. Allow explicitly selecting
physical hand while holding the existing outward validation and independent
fit checks. Legacy input remains unchanged. This is a review-only candidate;
no measurement or profile is updated. No admission of unreviewed face meshes.

## 7 December 2026 — Original club dot held-out follow-up

The owner authorized original-image investigation, local subpixel dot selection,
measured scale independent of saved optics, and targeted replacement of
unsuitable views. Base is the exact draft #425 head fcd8503. The narrow scope
is documented in GUIDED_CLUB_DOT_REVIEW.md. There is no tolerance relaxation,
benchmark change, physical gate approval, merge or release.

## 7 December 2026 — Recorded club surface at the club clip's own scale

Owner authorization follows the successful physical mark-review retest.
Base is draft #426 commit 4826b58. Keep optics and original frame provenance
unchanged; bind the separate board scale consistently through marker and
surface reviews, then preserve existing independent checks for live setup.
See CLUB_SURFACE_CAPTURE_BOARD_SCALE.md. No merge or physical gate approval.
