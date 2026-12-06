"""Known synthetic contact directions, with abstention when evidence is weak."""

from dataclasses import replace
from hashlib import sha256
from math import cos, radians, sin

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
    "board-1", "right", 0.1, normal_error_deg=0.1,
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

@pytest.mark.parametrize("invalid", [None, 0, -0.5, 90, True, float("nan"), "0.5"])
def test_unknown_normal_uncertainty_is_not_an_exact_plane(invalid):
    result = review_contact_swing_path(
        replace(REF, normal_error_deg=invalid), samples([0, -6, -12, -18]), (11, 12),
    )
    assert result.classification == "inconclusive"
    assert result.reason == "ground_normal_uncertainty_unknown"


def test_identical_nominal_lateral_path_can_be_inconclusive_for_rising_club_only():
    rising = tuple(
        replace(sample, landmark_mm=(x, y, 100 + 50 * i))
        for i, sample in enumerate(samples([0, -5, -10, -15]))
        for x, y, _ in [sample.landmark_mm]
    )
    level = tuple(
        replace(sample, landmark_mm=(x, y, 100))
        for sample in rising for x, y, _ in [sample.landmark_mm]
    )
    tight = replace(REF, normal_error_deg=0.25)
    wide = replace(REF, normal_error_deg=6.)
    assert review_contact_swing_path(tight, rising, (11, 12)).classification == "in_to_out"
    assert review_contact_swing_path(wide, level, (11, 12)).classification == "in_to_out"
    result = review_contact_swing_path(wide, rising, (11, 12))
    assert result.classification == "inconclusive"
    # With a possible normal tilted by -6 degrees around the target axis,
    # this very same trajectory is on the other side of the true target.
    beta = radians(6)
    assert -5 * cos(beta) + 50 * sin(beta) > 0


def test_angle_near_forward_boundary_cannot_be_promoted_on_either_hand():
    almost_across = tuple(
        replace(sample, landmark_mm=(6 * i, -100 * i, 50.))
        for i, sample in enumerate(samples([0, -1, -2, -3]))
    )
    for hand in ("left", "right"):
        result = review_contact_swing_path(
            replace(REF, hand=hand, normal_error_deg=4.), almost_across, (11, 12),
        )
        assert result.classification == "inconclusive"
