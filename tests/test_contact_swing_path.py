"""Known synthetic contact directions, with abstention when evidence is weak."""

from dataclasses import replace
from hashlib import sha256

import numpy as np
import pytest

from openflight.camera.contact_swing_path import (
    PathReference,
    PathSample,
    review_contact_swing_path,
)
from openflight.camera.ground_impact import GroundReference

REF = PathReference(
    GroundReference(np.zeros(3), np.array([0, 0, 1]), np.array([1, 0, 0]), np.zeros(3), 5),
    "board-1", "right", 0.1,
)


def samples(lateral):
    return tuple(
        PathSample(i + 10, sha256(str(i).encode()).hexdigest(), "board-1", (i * 25, y, 50 + 10 * i), 0.15, True)
        for i, y in enumerate(lateral)
    )


@pytest.mark.parametrize(
    ("y", "right", "left"),
    [
        ([0, -6, -12, -18], "in_to_out", "out_to_in"),
        ([0, 6, 12, 18], "out_to_in", "in_to_out"),
        ([0, 0, 0, 0], "neutral", "neutral"),
        ([0, 5, 0, 5], "inconclusive", "inconclusive"),
        ([0, 1, 2, 3], "inconclusive", "inconclusive"),
    ],
)
def test_valid_direction_independent_of_large_changing_height(y, right, left):
    observed = samples(y)
    result = review_contact_swing_path(REF, observed, (11, 12))
    assert result.classification == right
    assert not result.physically_validated
    assert review_contact_swing_path(replace(REF, hand="left"), observed, (11, 12)).classification == left


@pytest.mark.parametrize(
    "change",
    [
        {"observed": False}, {"frame_revision": "other"}, {"frame_index": 16},
        {"xyz_error_mm": 6.0}, {"xyz_error_mm": float("inf")}, {"landmark_mm": (50, -12, float("nan"))},
    ],
)
def test_missing_or_unproven_evidence_cannot_get_direction(change):
    original = samples([0, -6, -12, -18])
    altered = (original[0], original[1], replace(original[2], **change), original[3])
    assert review_contact_swing_path(REF, altered, (11, 12)).classification == "inconclusive"


def test_repeated_delivery_gaps_and_unproven_target_are_not_measurements():
    original = samples([0, -6, -12, -18])
    repeat = (*original[:3], replace(original[3], payload_sha256=original[2].payload_sha256))
    assert review_contact_swing_path(REF, repeat, (11, 12)).reason == "repeat_payloads_cannot_corroborate_motion"
    assert review_contact_swing_path(REF, original, (11, 13)).classification == "inconclusive"
    assert review_contact_swing_path(None, original, (11, 12)).classification == "inconclusive"
