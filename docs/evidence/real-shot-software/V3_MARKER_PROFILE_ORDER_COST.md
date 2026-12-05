# V3 real-shot marker association: candidate order cost

The real-shot replay association searched ordered subsets of up to eight
candidate image coordinates. Before this change it allocated Python tuples
containing complex coordinates and converted the tuples to an array at every
fit, including repeat fits within a contact window. The order depends only on
candidate count and subset size. Cache the 15 legal index layouts and gather
coordinates from the current frame. The largest layout is 6,720 × 5 entries;
all 15 total about 64 KiB. The cache holds no observations.

Row order, repeated values, stable ranking, geometric fits, ambiguity thresholds,
evidence classification and occlusion policy are unchanged. This touches the
real-shot replay module, not the private benchmark harness or its offline scorer.

## Software evidence

- The focused ordering regression checks exact original permutation equivalence
  for every supported shape, including repeated coordinate values and replacing
  coordinates between cached calls.
- A fixed-seed synthetic comparison of the old source and the edited source
  found byte-identical sorted JSON across 48 contact windows (432 input frames);
  inputs included four/five reference markers, unique and duplicate frames,
  missing/weak candidates and clutter up to the eight-candidate cap.
- Warmed replay-association timings, Linux Python/NumPy, one OpenBLAS thread,
  five interleaved before/after repeats, medians:
  - All 48 windows: 892 ms to 567 ms (36% less time).
  - Thirteen windows reaching eight candidates: 590 ms to 295 ms (50% less time).
- Local timing only, not a whole-application or physical camera benchmark.
