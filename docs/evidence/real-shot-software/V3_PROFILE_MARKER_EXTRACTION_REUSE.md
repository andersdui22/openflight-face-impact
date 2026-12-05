# Reuse same-frame component extraction for profiled tracking

The image-plane tracking path uses two different acceptance passes for sparse
markers and club-profile candidates. Both queried the same connected
components on the same luma, ball exclusion and thresholds. Profiled
tracking now calls the existing extractor once per requested threshold per
original frame. The later acceptance pass still runs with the same order,
limits, weak-vs-strong handling and candidate coordinates.

There is no cross-frame cache. A reused camera buffer with different pixels
produces fresh candidates. An explicitly duplicate frame still bypasses
detection. No profile, threshold, detection minimum, impact formula,
camera mode or benchmark path changes.

The synthetic regression fails on the previous code: the three threshold
calls occur twice on a sparse profiled frame. It now exercises three calls,
checks fresh contents on the next frame and no extraction for a duplicate.
Run with:

```sh
uv run --extra camera pytest -q tests/test_real_shot_tracking.py -k profile_reuses
```

The Windows package workflow now includes this source file in its PR path
filter, so tracker changes receive the same existing packaged smoke tests.
