"""Pure replay checks against known geometry and original-frame provenance."""

from dataclasses import replace
from hashlib import sha256

import numpy as np
import pytest

from openflight.camera.ground_impact import GroundReference
from openflight.camera.ground_replay_evidence import (
    GroundFrameOrigin,
    GroundReplayPose,
    analyze_ground_replay,
)
from openflight.camera.rigid_frame import RigidFrameTransform


@pytest.fixture
def replay():
    reference = GroundReference(
        np.zeros(3), np.array([0, 0, 1]), np.array([1, 0, 0]),
        np.array([0, 0, 21]), 1.0,
    )
    sole = np.array([[0, -2, 0], [0, 2, 0], [3, 0, 3]])
    origins = tuple(
        GroundFrameOrigin(
            "original-synthetic", 40 + i, 901 + i,
            sha256(bytes([i, 128])).hexdigest(),
            sha256(bytes([i])).hexdigest(),
            None,
        )
        for i in range(4)
    )
    poses = tuple(
        GroundReplayPose(origin, RigidFrameTransform(np.eye(3), np.array([x, 0, z])))
        for origin, (x, z) in zip(origins, [(-15, 5), (-5, -5), (5, -10), (15, 10)])
    )
    return reference, sole, origins, poses


def test_ground_crossing_and_low_point_are_distinct_model_outcomes(replay):
    result = analyze_ground_replay(*replay)
    contact = result.first_contact
    assert (contact.status, contact.frame_bracket, contact.relation) == (
        "estimated", (40, 41), "before_ball",
    )
    assert contact.fraction == pytest.approx(0.5)
    assert contact.ball_relative_mm == pytest.approx(-10)
    assert contact.clearance_mm == pytest.approx(0)
    low = result.low_point
    assert (low.status, low.sample_frame, low.frame_bracket, low.relation) == (
        "sampled", 42, (41, 43), "after_ball",
    )
    assert low.ball_relative_mm == pytest.approx(5)
    assert low.clearance_mm == pytest.approx(-10)
    assert low.fraction is None


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"frame_index": 39}, "noncontiguous_original_frames"),
        ({"frame_index": 40}, "noncontiguous_original_frames"),
        ({"delivery_sequence": 901}, "nonconsecutive_delivery_evidence"),
        ({"delivery_sequence": 903}, "nonconsecutive_delivery_evidence"),
        ({"delivery_sequence": None}, "invalid_original_frame_basis"),
        ({"delivery_sequence": True}, "invalid_original_frame_basis"),
        ({"recording_id": "unrelated"}, "mixed_recording_evidence"),
        ({"recording_id": ""}, "invalid_original_frame_basis"),
        ({"duplicate_of_index": 0}, "repeated_frame_evidence"),
        ({"payload_sha256": "missing"}, "invalid_original_frame_basis"),
        ({"luminance_sha256": ""}, "invalid_original_frame_basis"),
    ],
)
def test_original_window_must_be_contiguous_unique_and_known(replay, changes, reason):
    reference, sole, origins, poses = replay
    mutated = (origins[0], replace(origins[1], **changes), *origins[2:])
    _assert_withheld(analyze_ground_replay(reference, sole, mutated, poses), reason)


@pytest.mark.parametrize("hash_field", ["payload_sha256", "luminance_sha256"])
def test_nonadjacent_pixel_or_payload_repeat_with_distinct_sequence(replay, hash_field):
    reference, sole, origins, poses = replay
    twin = replace(origins[-1], **{hash_field: getattr(origins[0], hash_field)})
    _assert_withheld(
        analyze_ground_replay(reference, sole, (*origins[:-1], twin), poses),
        "repeated_frame_evidence",
    )


def test_truncated_reordered_or_missing_pose_records_do_not_bridge(replay):
    reference, sole, origins, poses = replay
    _assert_withheld(
        analyze_ground_replay(reference, sole, origins[:1], poses),
        "missing_original_frame_bracket",
    )
    _assert_withheld(
        analyze_ground_replay(reference, sole, origins, poses[1:]),
        "missing_or_extra_replay_poses",
    )
    _assert_withheld(
        analyze_ground_replay(reference, sole, origins, (poses[1], poses[0], *poses[2:])),
        "pose_original_frame_mismatch",
    )
    _assert_withheld(
        analyze_ground_replay(reference, sole, origins, (replace(poses[0], ground_from_club=None), *poses[1:])),
        "missing_or_unqualified_replay_pose",
    )


def test_pose_must_be_bound_to_same_image_not_just_matching_index(replay):
    reference, sole, origins, poses = replay
    unrelated_same_index = replace(origins[0], luminance_sha256="a" * 64)
    _assert_withheld(
        analyze_ground_replay(
            reference, sole, origins, (replace(poses[0], origin=unrelated_same_index), *poses[1:]),
        ),
        "pose_original_frame_mismatch",
    )


def test_reference_must_still_be_metric_and_available(replay):
    _reference, sole, origins, poses = replay
    _assert_withheld(
        analyze_ground_replay(None, sole, origins, poses),
        "missing_metric_plane_ball_or_sole",
    )


def _assert_withheld(result, reason):
    for outcome in (result.first_contact, result.low_point):
        assert outcome.status == "withheld"
        assert outcome.reason == reason
        assert outcome.frame_bracket is None
        assert outcome.ball_relative_mm is None
