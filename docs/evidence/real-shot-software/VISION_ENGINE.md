# Intelligent Vision Engine: first integrated software milestone

Starting point: PR #76 at `44761d200a70ab18c13ca0932148185174709747`;
PRs #67–76 are draft and stacked. The owner deferred all physical work.

The live panel reviews at most 12 samples from a short uninterrupted
buffer, and distinguishes repeated luma images from distinct images.
It reports near-black and near-ceiling coverage, marker candidate
contrast, round- and face-outline support, host delivery and explicit
abstention. Noise is an inter-frame luma delta on comparable flat
midtone areas; edge spread is a radial transition proxy from eligible
round outlines. Neither is sensor exposure, driver clipping, verified
motion blur or measured ball identity. Threshold suggestions require
repeat support and are preview-only with explicit Apply.

The camera's native presets, factory driver ranges and restore are
still separate from preview profiles. Driver acceptance now remains
distinct from observed readback, and stale saved control profiles
explain why they cannot be applied without writing anything. A 210 FPS
manual starter is not labeled as a factory default.

Development evidence: 65 focused Python tests and five relevant
Chromium flows passed; React production build passed. Replay of 36
distinct frames across three owner-authorized IR captures retained
all original luma hashes. All tested frames were dark; only 3 supplied
a sole round contour candidate, none a face outline, and none supported
the noise, edge-spread or threshold suggestions. This does not establish
camera performance, true-ball visibility, an optimal profile, or
successful live operation at nominal FPS. Driver-specific controls not
reported through the current Windows interfaces remain unavailable.

Open work: compare model-independent candidates and motion evidence
without changing tracking defaults, and integrate the next automatic
checkerboard workflow. No physical or benchmark test, no merge.
