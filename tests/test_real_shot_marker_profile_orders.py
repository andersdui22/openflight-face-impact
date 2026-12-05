"""Regression coverage for stable, coordinate-independent candidate ordering."""

from itertools import permutations

import numpy as np

from openflight.camera.real_shot_marker_profile import _candidate_order_indices


def test_order_layout_matches_original_permutations_for_all_supported_shapes():
    # Coordinates intentionally repeat to verify that positional permutations
    # retain duplicates and stable tie order.
    candidates = np.array([3 + 4j, 2 + 5j, 3 + 4j, 0j, 5j, 6j, 7j, 8j])
    for candidate_count in range(3, 9):
        for count in range(3, min(candidate_count, 5) + 1):
            order_indices = _candidate_order_indices(candidate_count, count)
            for points in (candidates[:candidate_count], -candidates[:candidate_count]):
                expected = np.asarray(list(permutations(points, count)))
                np.testing.assert_array_equal(points[order_indices], expected)
            assert not order_indices.flags.writeable
            assert order_indices is _candidate_order_indices(candidate_count, count)
