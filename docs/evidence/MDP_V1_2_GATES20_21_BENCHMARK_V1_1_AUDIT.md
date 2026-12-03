# Gates 20–21 Benchmark V1.1 intake audit

Verified baseline is open draft PR #63, branch
`mdp-v1.2/gates20-21-marker-tracking`, at
`7d98710bf050ae58fcbf2271e54a016ecf19fc3f`. Scope is the existing offline
authorization under Project Law V1.1 and Master Development Plan V1.2
(`3ae8769363814e9dc9c8007927c0438ab0f2c811`).

Independent QA reported A 8/29 (27.6% recall), B 0/3, local identities
0/3, A407 reacquisition failed and no ball departure in A or B. Three runs
of each dataset were identical. Duplicate and overlap abstention checks
passed. These figures are QA-reported and awaiting reproduction.

## Required inputs

The workspace has three earlier diagnostic ZIPs with 40 native frame
entries each. GitHub has no matching benchmark artifact by name and no
benchmark branch. The repository's existing JSON scorer predates V1.1.
The original file names and SHA-256 values for the QA package are unknown.
Required inputs are:

- Dataset A `7237cd67`: original 1,051-frame NV12 capture with its index,
  timestamps and payload checksums.
- Dataset B `cc41e9ee`: original 1,048-frame NV12 capture with the same
  metadata. Keep it separate from development and tuning.
- The unmodified V1.1 labels and acceptance criteria for A and B, including
  the centroid labels, local-ID relations, reacquisition and departure.
- Dot's frozen extraction/tracking configuration, integration guide and
  independent evaluator with its invocation and dependency versions.
- The authoritative SHA-256 manifest covering the benchmark inputs.

## Static source findings

At A407, the relevant source path is `analyze_recording` →
`extract_unlabelled_bright_markers` → `MarkerTracker.update`.
The original pixels and frozen configuration are needed to identify the
actual rejection step for each of the four QA-approved dots.

| Stage | Verified baseline behavior | Check on original pixels |
| --- | --- | --- |
| Ball mask | A detected ball zeros a disk with the rounded radius plus 2 px before the marker detector runs. | Compare unchanged and masked rasters around each annotated centre. |
| Threshold | `THRESH_BINARY` and centroid support use strict Y > threshold. | List connected components before and after the threshold and inspect pixels exactly at the configured value. |
| Area and shape | Filtering uses contour area (default minimum 5 px²) and circularity ≥ 0.6. A thin component can contain bright pixels with little enclosed contour area. | Record component pixel count, contour area, perimeter, circularity and elongation separately. |
| Border and centroid | Border-touching bounds and zero-area moments are rejected. Weighted and binary centroids are calculated for survivors. | Record bounds and centroid eligibility for each matching component. |
| Candidate count | More than 32 raises in extraction. Replay passes a lower count limit of 3 or 4 and replaces the whole set with null when exceeded. | Compare raw survivors, candidates exported to replay and observations accepted by the tracker. If the count is exactly three after extraction, the four-marker replay count cap did not remove the fourth. |
| Local association | Four points are required when no last geometry is available. Three are needed during association. A failed fit or ambiguity returns no new accepted identities. | Compare observations, residuals, runner-up margin and continuity state from the last successful association through A407. |
| Motion and reacquisition | The 35 px movement limit scales with the missing-frame streak. After more than three misses the unreferenced geometry is forgotten. The next valid four-point frame starts a new local generation. | Inspect the preceding loss streak and test whether a viable transform was rejected by the motion or ambiguity gate. |
| Faint fourth marker | Weak search requires exactly three extracted points and an already accepted fit. The weak candidate is diagnostic and does not become an accepted observation. | Compare predicted neighbourhoods, weak candidate shape/contrast and accepted associations separately. |

## Separate ball-departure audit

The baseline requires exactly one contour above the area minimum before
checking circularity ≥ 0.55 and the border. The enclosing radius must be
positive and at most one quarter of the smaller image dimension. Fill
ratio must be ≥ 0.45. Extraction rejections collapse to a missing
observation, which hides the rejection reason in the exported report.

The stationary reference needs three qualifying observations. Radius
ratio must stay in [0.65, 1.5]. First movement must exceed the stationary
tolerance and reach at least one reference radius. Confirmation requires
a subsequent aligned, outward observation. A missing or repeated frame
clears the pending movement vector even when an established anchor
survives. That mechanism can prevent confirmation across occlusion;
the root cause for A405–412, including A408–409, is unverified.
Inspect each frame's contour, filtering decision, anchor streak, radius
ratio, gap state, displacement and confirmation separately. No one of
these states establishes the physical contact time.

## Acceptance and stop condition

Verify each input's SHA-256 and reproduce the reported baseline three
times at the PR #63 SHA before changing the algorithm. Then develop
against A and freeze the code and config before running B. Apply the
unmodified evaluator, measure elapsed time per frame and make its exit
status and deterministic-output comparison required for acceptance.
Benchmark CI was not wired to an assumed interface and no acceptance
pass was recorded. No production code, recording, camera profile,
labels or release changed in this audit.
