# Gates 20–21 compact Benchmark V1.1 replay

The verified private transfer contains byte-identical native subsets of
A (234 frames) and B (41 frames), independent labels, frozen configuration
and evaluator. No recordings or labels were committed. Both splits
reproduced their original-archive PR #63 results in three processes.
Both baseline scores failed acceptance. Code was frozen at 04d8d23
before opening B for its separate stress run.

A407's fourth component has nine bright pixels but only 4 px² contour
area, below the 5 px² minimum. It passes circularity (0.645 vs 0.6).
Including Y=100 leaves its count unchanged and removing the ball mask
leaves this component unchanged. Exactly four components are present
after masking and before contour filters.

Offline extraction now counts threshold-inclusive bright pixels and
retains shape, contrast and centroids. Underconstrained geometry can
retain image measurements with tentative frame-local IDs. The movement
budget scales with the image-plane extent of the geometry and bounded
gap length, while residual and alternative margin remain mandatory.

In A405–412, baseline stationarity was never established. Circularity
at A405/A406 was 0.318/0.233 and radius 9.82/9.53 px. A407 gave one ball
candidate (radius 9.49 px, fill 0.637). A408 had fragmented contour
(circularity 0.240, radius 9.62 px, fill 0.440). A409 and A410 had
radius 10.11/10.67 px, circularity 0.436/0.392, fill 0.537/0.630.
A411 had radius 12.26 px, circularity 0.283 and fill 0.410; A412 had
no viable full ball. The new offline ball candidate filter uses the
convex envelope for shape, retains a measured fill guard and checks a
lower segmentation level when no primary candidate qualifies.

At 2 px A improved from 8/29 to 27/29 (93.1% recall; exhaustive
precision 18/18). It had 3/3 local ID relations, reacquired at 407,
and emitted bracket 408–409. All three runs passed.
B improved from 0/3 to 3/3 and preserved duplicate and overlap
abstention. No false fourth marker was reported. It emitted a first
movement candidate at 554 without an adjacent stationary bracket and
failed the required 550–551 departure check. All three runs failed
acceptance. Each split was deterministic. B was not used for tuning.

Medians were 2.32–2.39 ms/frame for A and 2.36–2.47 for B. p95 ranged
2.86–3.26 and 2.75–3.49 ms respectively. The timer covers payload read
through image analysis. Physical gates remain open.

For private automated acceptance, use the transfer requirements lock
with uv run --no-project --python 3.12 --with-requirements and execute
scripts/check-marker-benchmark-v11.py with the original ZIP, --checkout
pointing to the clean worktree, --commit the frozen SHA, and --out
as a new private directory. Use --split B --stress-test only after
freezing A changes. This command fails for any failed score or
nondeterministic output. The private archive is unavailable to hosted CI.
