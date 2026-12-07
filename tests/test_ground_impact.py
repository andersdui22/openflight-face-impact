"""Known synthetic ground and low-point geometry, independent of camera or tracker."""

import numpy as np
import pytest

from openflight.camera.ground_impact import (
    GroundReference,
    SolePoseSample,
    analyze_ground_and_low_point,
)
from openflight.camera.rigid_frame import RigidFrameTransform

SOLE = np.array([[0.0, -4.0, 0.0], [0.0, 4.0, 0.0], [6.0, 0.0, 2.0]])


def _reference(ball_x=0.0):
    return GroundReference(
        np.zeros(3),
        np.array([0, 0, 1]),
        np.array([1, 0, 0]),
        np.array([ball_x, 0, 21]),
        1.0,
    )


def _samples(*points):
    return tuple(
        SolePoseSample(index + 10, RigidFrameTransform(np.eye(3), np.array([x, 0, z])))
        for index, (x, z) in enumerate(points)
    )


@pytest.mark.parametrize(
    ("ball_x", "relation"), [(0, "after_ball"), (4, "at_ball"), (9, "before_ball")]
)
def test_distinct_first_crossing_and_sampled_low_point(ball_x, relation):
    samples = _samples((0, 2), (6, -1), (12, -3), (18, 3))
    result = analyze_ground_and_low_point(_reference(ball_x), SOLE, samples)
    contact = result.first_contact
    assert contact.status == "estimated"
    assert contact.frame_bracket == (10, 11)
    assert contact.fraction == pytest.approx(2 / 3)
    assert contact.ball_relative_mm == pytest.approx(4 - ball_x)
    assert contact.relation == relation
    low = result.low_point
    assert low.status == "sampled"
    assert low.frame_bracket == (11, 13)
    assert low.sample_frame == 12
    assert low.ball_relative_mm == pytest.approx(12 - ball_x)
    assert low.clearance_mm == -3


def test_tilted_ground_and_frame_transform_equivalence():
    samples = _samples((0, 2), (6, -1), (12, -3), (18, 3))
    reference = _reference()
    # Map into another right-handed frame with the ground normal and target no longer XY.
    parent = RigidFrameTransform(np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]]), np.array([7, -4, 9]))
    transformed = GroundReference(
        parent.apply(reference.plane_origin_mm[None, :])[0],
        parent.rotation @ reference.outward_normal,
        parent.rotation @ reference.target_forward,
        parent.apply(reference.stationary_ball_center_mm[None, :])[0],
        reference.near_ball_mm,
    )
    transformed_samples = tuple(
        SolePoseSample(sample.frame_index, parent.compose(sample.ground_from_club))
        for sample in samples
    )
    assert analyze_ground_and_low_point(transformed, SOLE, transformed_samples) == (
        analyze_ground_and_low_point(reference, SOLE, samples)
    )


def test_qualified_non_crossing_still_has_sampled_low_point():
    result = analyze_ground_and_low_point(_reference(), SOLE, _samples((-4, 2), (0, 1), (4, 2)))
    assert result.first_contact.status == "no_crossing_in_model"
    assert result.first_contact.ball_relative_mm is None
    assert result.low_point.status == "sampled"
    assert result.low_point.clearance_mm == 1


def test_missing_metric_inputs_and_missing_pose_withhold_both_results():
    samples = _samples((0, 2), (6, -1), (12, 2))
    for reference, sole, observations, reason in [
        (None, SOLE, samples, "missing_metric_plane_ball_or_sole"),
        (_reference(), None, samples, "missing_metric_plane_ball_or_sole"),
        (_reference(), SOLE, samples[:1], "missing_pose_bracket"),
        (_reference(), SOLE, samples[::2], "noncontiguous_pose_evidence"),
        (
            _reference(),
            SOLE,
            (samples[0], SolePoseSample(11, None), samples[2]),
            "missing_or_unqualified_pose",
        ),
    ]:
        result = analyze_ground_and_low_point(reference, sole, observations)
        for observation in (result.first_contact, result.low_point):
            assert observation.status == "withheld"
            assert observation.reason == reason
            assert observation.ball_relative_mm is None


def test_already_below_does_not_fabricate_first_contact():
    result = analyze_ground_and_low_point(_reference(), SOLE, _samples((0, -1), (2, -3), (4, 1)))
    assert result.first_contact.reason == "initial_sole_not_above_ground"
    assert result.low_point.clearance_mm == -3


def test_edge_or_plateau_does_not_fabricate_bracketed_low_point():
    edge = analyze_ground_and_low_point(_reference(), SOLE, _samples((0, 2), (2, 1), (4, 0)))
    assert edge.low_point.reason == "lowest_sample_not_bracketed"
    plateau = analyze_ground_and_low_point(
        _reference(), SOLE, _samples((0, 2), (2, 1), (4, 1), (6, 2))
    )
    assert plateau.low_point.reason == "ambiguous_lowest_sample"


def test_simultaneous_sole_points_at_different_ball_offsets_are_ambiguous():
    sole = np.array([[0, 0, 0], [3, 0, 0]])
    result = analyze_ground_and_low_point(_reference(), sole, _samples((0, 2), (2, -1), (4, 2)))
    assert result.first_contact.reason == "ambiguous_first_contact_offset"
    assert result.low_point.reason == "ambiguous_lowest_offset"


def test_crossing_interpolates_same_vertex_even_if_lowest_vertex_changes():
    sole = np.array([[0, 0, 0], [5, 0, 0.5]])
    angle = np.deg2rad(20)
    sine, cosine = np.sin(angle), np.cos(angle)
    tilt = np.array([[cosine, 0, sine], [0, 1, 0], [-sine, 0, cosine]])
    points = (
        SolePoseSample(10, RigidFrameTransform(np.eye(3), np.array([0, 0, 1]))),
        SolePoseSample(11, RigidFrameTransform(tilt, np.array([10, 0, 1]))),
        SolePoseSample(12, RigidFrameTransform(tilt, np.array([20, 0, 5]))),
    )
    result = analyze_ground_and_low_point(_reference(), sole, points)
    crossing_fraction = 1.5 / (0.5 + 5 * sine - 0.5 * cosine)
    lowest_offset = 10 + 5 * cosine + 0.5 * sine
    assert result.first_contact.fraction == pytest.approx(crossing_fraction)
    assert result.first_contact.ball_relative_mm == pytest.approx(
        5 + crossing_fraction * (lowest_offset - 5)
    )
    assert result.low_point.ball_relative_mm == pytest.approx(lowest_offset)


def test_large_rotation_withholds_contact_chord_but_not_qualified_samples():
    inverted_xz = np.diag([-1, 1, -1])
    points = (
        SolePoseSample(10, RigidFrameTransform(np.eye(3), np.array([0, 0, 3]))),
        SolePoseSample(11, RigidFrameTransform(inverted_xz, np.array([10, 0, 1]))),
        SolePoseSample(12, RigidFrameTransform(inverted_xz, np.array([20, 0, 5]))),
    )
    result = analyze_ground_and_low_point(_reference(), SOLE, points)
    assert result.first_contact.reason == "sole_rotation_too_large_for_chord_model"
    assert result.first_contact.ball_relative_mm is None
    assert result.low_point.clearance_mm == -1


def test_invalid_reference_is_not_a_valid_no_contact_result():
    invalid = GroundReference(np.zeros(3), np.array([0, 0, 1]), np.array([0, 0, 1]), np.ones(3), 1)
    with pytest.raises(ValueError, match="ground-plane component"):
        analyze_ground_and_low_point(invalid, SOLE, _samples((0, 2), (2, 1)))


def test_plot_preserves_the_range_for_equally_low_vertices_without_inventing_a_point():
    sole = np.array([[0, 0, 0], [3, 0, 0]])
    result = analyze_ground_and_low_point(_reference(), sole, _samples((0, 2), (2, -1), (4, 2)))
    assert result.first_contact.status == result.low_point.status == "withheld"
    assert [row.frame_index for row in result.clearance_samples] == [10, 11, 12]
    assert [row.clearance_mm for row in result.clearance_samples] == [2, -1, 2]
    assert [(row.ball_relative_min_mm, row.ball_relative_max_mm) for row in result.clearance_samples] == [
        (0, 3), (2, 5), (4, 7),
    ]
    broken = analyze_ground_and_low_point(_reference(), sole, _samples((0, 2), (2, -1), (4, 2))[::2])
    assert broken.clearance_samples == ()


@pytest.mark.parametrize("min_phase", (.5, .24))
def test_clear_sampled_sole_cannot_certify_no_crossing_when_rotation_dips_between_frames(min_phase):
    def pose_at(degrees, x, height):
        angle = np.deg2rad(degrees)
        c, s = np.cos(angle), np.sin(angle)
        tilt = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        return SolePoseSample(x, RigidFrameTransform(tilt, np.array([x * 4., 0, height])))

    sole = np.array([[0., 0., -60.], [3., 0., -55.]])
    theta = np.deg2rad(20.)
    target = theta * (min_phase - .5)
    dz = -60. * theta * np.sin(target)
    start_height = 60. * np.cos(target) - dz * min_phase - .02
    points = (
        pose_at(-10, 10, start_height), pose_at(10, 11, start_height + dz), pose_at(10, 12, 65.),
    )
    if min_phase != .5:
        assert start_height + dz / 2 > 60.  # Even the midpoint is clear in this case.
    result = analyze_ground_and_low_point(_reference(), sole, points)

    assert all(row.clearance_mm > 0 for row in result.clearance_samples)
    assert result.first_contact.status == "withheld"
    assert result.first_contact.reason == "rotating_sole_path_crosses_between_clear_samples"
    assert result.first_contact.ball_relative_mm is None
    assert analyze_ground_and_low_point(
        _reference(), sole, (pose_at(-10, 10, 60.5), pose_at(10, 11, 60.5)),
    ).first_contact.status == "no_crossing_in_model"
