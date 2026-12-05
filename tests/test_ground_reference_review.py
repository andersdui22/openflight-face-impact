"""A translated, tilted ground plane with independent synthetic truth."""

from dataclasses import replace

import numpy as np
import pytest
from test_ground_replay_evidence import replay  # noqa: F401

from openflight.camera.ground_reference_review import (
    GroundLandmark,
    GroundReferenceEvidence,
    review_ground_reference,
)
from openflight.camera.ground_replay_evidence import analyze_ground_replay


@pytest.fixture
def measured():
    rotation = np.array([[0.8, 0, 0.6], [0, 1, 0], [-0.6, 0, 0.8]])
    origin = np.array([14, 89, -13])

    def point(label, x, y, z=0):
        return GroundLandmark(label, "metric-camera", tuple(rotation @ [x, y, z] + origin))

    fit = tuple(
        point(f"fit-{i}", *xy)
        for i, xy in enumerate([(0, 0), (60, 0), (0, 55), (60, 55)])
    )
    held_out = tuple(
        point(f"check-{i}", *xyz)
        for i, xyz in enumerate([(-10, -5, 0.25), (50, -5, -0.5), (-10, 70, 0.5)])
    )
    return fit, held_out, {
        "address_ball": point("ball", 15, 5, 22),
        "direction": (point("tee end", -30, -20), point("target end", 40, -20)),
        "evidence": GroundReferenceEvidence(
            "metric-camera", "fit-observations", "check-observations", (0.6, 0, 0.8), 0.6, 2,
        ),
    }


def test_tilted_ground_review_preserves_scale_orientation_and_independent_residuals(measured):
    fit, held_out, kwargs = measured
    result = review_ground_reference(fit, held_out, **kwargs)
    assert result.physically_validated is False
    assert result.fit_landmark_ids == tuple(point.landmark_id for point in fit)
    assert result.held_out_landmark_ids == tuple(point.landmark_id for point in held_out)
    assert result.direction_landmark_ids == ("tee end", "target end")
    assert result.ball_height_mm == pytest.approx(22)
    assert result.fit_max_error_mm == pytest.approx(0, abs=1e-10)
    assert result.held_out_max_error_mm == pytest.approx(0.5)
    assert result.held_out_rms_mm == pytest.approx(np.sqrt(0.5625 / 3))
    assert np.linalg.det(result.metric_from_ground.rotation) == pytest.approx(1)
    np.testing.assert_allclose(
        result.metric_from_ground.rotation,
        [[0.8, 0, 0.6], [0, 1, 0], [-0.6, 0, 0.8]],
        atol=1e-10,
    )
    reference = result.reference_in_metric_frame
    np.testing.assert_allclose(reference.plane_origin_mm, [26, 94, -22], atol=1e-10)
    assert reference.near_ball_mm == 2
    np.testing.assert_allclose(
        result.metric_from_ground.inverse().apply([reference.stationary_ball_center_mm]),
        [[0, 0, 22]], atol=1e-10,
    )


@pytest.mark.parametrize(
    ("updates", "match"),
    [
        ({"held_out_evidence_id": "fit-observations"}, "separately identified"),
        ({"metric_frame_id": "unrelated"}, "same measured metric frame"),
        ({"plane_error_mm": 0}, "invalid plane-error"),
        ({"near_ball_mm": -2}, "invalid plane-error"),
        ({"outward_hint": (0, 1, 0)}, "outward direction"),
        ({"outward_hint": (-0.6, 0, -0.8)}, "address ball center"),
        ({"outward_hint": (0, 0, np.inf)}, "finite XYZ"),
    ],
)
def test_incompatible_evidence_withholds_by_error(measured, updates, match):
    fit, held_out, kwargs = measured
    kwargs["evidence"] = replace(kwargs["evidence"], **updates)
    with pytest.raises(ValueError, match=match):
        review_ground_reference(fit, held_out, **kwargs)


def test_holdout_is_never_reused_or_fitted_away(measured):
    fit, held_out, kwargs = measured
    point = held_out[-1]
    displaced = replace(point, xyz_mm=tuple(np.array(point.xyz_mm) + [2.4, 0, 3.2]))
    with pytest.raises(ValueError, match="held-out landmarks disagree"):
        review_ground_reference(fit, (*held_out[:-1], displaced), **kwargs)
    with pytest.raises(ValueError, match="IDs must be distinct"):
        review_ground_reference(fit, (*held_out[:-1], fit[0]), **kwargs)
    with pytest.raises(ValueError, match="positions must be distinct"):
        review_ground_reference(
            fit, (*held_out[:-1], replace(fit[0], landmark_id="renamed")), **kwargs,
        )


@pytest.mark.parametrize("degenerate_group", ["fit", "held-out"])
def test_both_plane_groups_need_two_dimensional_spread(measured, degenerate_group):
    fit, held_out, kwargs = measured
    a, b = np.array(fit[0].xyz_mm), np.array(fit[1].xyz_mm)
    collinear = tuple(
        replace(p, xyz_mm=tuple(a + (i + 2) * (b - a)))
        for i, p in enumerate(fit if degenerate_group == "fit" else held_out)
    )
    with pytest.raises(ValueError, match=f"{degenerate_group} landmarks do not resolve"):
        if degenerate_group == "fit":
            review_ground_reference(collinear, held_out, **kwargs)
        else:
            review_ground_reference(fit, collinear, **kwargs)


def test_target_direction_requires_two_resolvable_landmarks_on_plane(measured):
    fit, held_out, kwargs = measured
    start, end = kwargs["direction"]
    for delta, reason in [
        (np.array([0.6, 0, 0.8]) * 3, "must lie"),
        (np.array([0.8, 0, -0.6]) * 0.1, "not resolved"),
    ]:
        kwargs["direction"] = (start, replace(end, xyz_mm=tuple(np.array(start.xyz_mm) + delta)))
        with pytest.raises(ValueError, match=reason):
            review_ground_reference(fit, held_out, **kwargs)


def test_reviewed_reference_consumes_frame_bound_metric_poses(measured, replay):  # noqa: F811
    fit, held_out, options = measured
    review = review_ground_reference(fit, held_out, **options)
    _, sole, original_frames, local_poses = replay
    native_metric_poses = tuple(
        replace(pose, ground_from_club=review.metric_from_ground.compose(pose.ground_from_club))
        for pose in local_poses
    )
    result = analyze_ground_replay(review.reference_in_metric_frame, sole, original_frames, native_metric_poses)
    assert result.first_contact.status == "estimated"
    assert result.first_contact.frame_bracket == (40, 41)
    assert result.first_contact.ball_relative_mm == pytest.approx(-10)
    assert result.low_point.status == "sampled"
    assert result.low_point.sample_frame == 42
    assert result.low_point.ball_relative_mm == pytest.approx(5)
