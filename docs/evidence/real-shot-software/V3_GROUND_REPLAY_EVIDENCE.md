# Ground Impact and Low Point: qualified replay adapter

`analyze_ground_replay` is a pure, offline entry point. Its two outcomes are
separate and conditional: a first descending geometric intersection with the
modeled plane along a sole-vertex chord, and the lowest interior sampled
sole position. Neither is an observation of contact or a physically validated
measurement. `fraction` is chord interpolation, never exposure time.

Pass the same ordered window twice as independent evidence: origins derived
from the verified original recording and qualified poses carrying their own
bound origin. The original-window producer must verify payload SHA-256, hash
the decoded unmodified luma plane, and check duplicate provenance over the
recording; `duplicate_of_index=None` means checked, not unknown. Use original
frame indices and driver delivery sequence, not new replay counters. Distinct
hashes and intact delivery do **not** prove independent exposures or camera
cadence. Neither host nor driver timestamps are used. Missing/estimated-marker
or ambiguous poses are not substitutes: supply no transform. A measured ground
plane, ball reference, and sole/pose geometry in one metric system remain
independent prerequisites. This software adapter verifies the correspondence
of provided evidence; it does not read or authenticate an archive or certify a
pose. It does not attach to live capture or persist measurements.

Synthetic test: a rigid sole moves from 5 mm above to 5 mm below the plane at
frames 40–41, first crossing at −10 mm relative to the stationary ball. Its
lowest sampled point is at frame 42 (+5 mm relative to ball, −10 mm modeled
clearance). Tests withhold both results across missing/gapped/reordered frames,
delivery gaps, repeats (including equal luma with different payloads), unknown
frame evidence, mismatched pose provenance, and missing reference.
