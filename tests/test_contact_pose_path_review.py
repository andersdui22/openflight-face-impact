"""Frame-order pose models with controlled synthetic contact geometry."""

import cv2 as cv
import numpy as np
import pytest
from test_contact_ball_motion_review import scene

from openflight.camera.rigid_frame import RigidFrameTransform

# pylint: disable=no-member


@pytest.mark.parametrize("curved", (False, True))
def test_three_pose_path_reduces_to_original_chord_for_constant_step(curved):
    from openflight.camera.contact_pose_path_review import review_contact_pose_path

    profile, before, after = scene(curved, outgoing_x=0., approach=(1., 0., 4.))
    left, right = before.camera_from_face, after.camera_from_face
    prior = RigidFrameTransform(left.rotation, 2 * left.translation_mm - right.translation_mm)
    review = review_contact_pose_path(profile, prior, before, after)
    assert review.baseline is not None
    assert review.three_pose is not None
    assert review.three_pose.x_mm == pytest.approx(review.baseline.x_mm, abs=1e-8)
    assert review.three_pose.y_mm == pytest.approx(review.baseline.y_mm, abs=1e-8)
    assert review.physically_validated is review.sensor_contact_time_known is False


@pytest.mark.parametrize("curved", (False, True))
def test_following_pose_matches_chord_with_constant_steps(curved):
    from openflight.camera.contact_pose_path_review import review_contact_pose_path

    profile, before, after = scene(curved, outgoing_x=0., approach=(1., 0., 4.))
    left, right = before.camera_from_face, after.camera_from_face
    following = RigidFrameTransform(left.rotation, 2 * right.translation_mm - left.translation_mm)
    result = review_contact_pose_path(profile, following, before, after, neighbor="following")
    assert result.three_pose.x_mm == pytest.approx(result.baseline.x_mm, abs=1e-8)
    assert result.three_pose.y_mm == pytest.approx(result.baseline.y_mm, abs=1e-8)
    assert result.physically_validated is result.sensor_contact_time_known is False


def test_following_pose_changes_only_the_diagnostic_curve():
    from openflight.camera.contact_pose_path_review import review_contact_pose_path

    profile, before, after = scene(outgoing_x=0., approach=(0., 0., 4.))
    left, right = before.camera_from_face, after.camera_from_face
    following = RigidFrameTransform(
        left.rotation, 2 * right.translation_mm - left.translation_mm + [12., 0., 0.],
    )
    result = review_contact_pose_path(profile, following, before, after, neighbor="following")
    assert result.baseline.x_mm == pytest.approx(0., abs=1e-6)
    assert result.three_pose.x_mm == pytest.approx(1.5, abs=1e-6)


def test_frame_order_curvature_can_move_contact_without_moving_observed_endpoints():
    from openflight.camera.contact_pose_path_review import review_contact_pose_path

    profile, before, after = scene(outgoing_x=0., approach=(0., 0., 4.))
    left = before.camera_from_face
    prior = RigidFrameTransform(left.rotation, left.translation_mm + [12., 0., -8.])
    comparison = review_contact_pose_path(profile, prior, before, after)
    assert comparison.baseline.x_mm == pytest.approx(0., abs=1e-6)
    assert comparison.three_pose.x_mm == pytest.approx(1.5, abs=1e-6)
    assert comparison.three_pose_reason is None
    assert comparison.baseline is not comparison.three_pose


def test_ambiguous_prior_orientation_withholds_only_the_three_pose_comparison():
    from openflight.camera.contact_pose_path_review import review_contact_pose_path

    profile, before, after = scene(outgoing_x=0.)
    left = before.camera_from_face
    near_halfturn = cv.Rodrigues(np.array([0., 0., np.pi - 0.0001]))[0]
    prior = RigidFrameTransform(near_halfturn, left.translation_mm - [0., 0., 3.])
    result = review_contact_pose_path(profile, prior, before, after)
    assert result.baseline is not None
    assert result.three_pose is None
    assert "unique local orientation" in result.three_pose_reason


def _native_path():
    from types import SimpleNamespace

    from test_real_shot_live_metric import _native_sample, _scene

    profile, observations, report, shot = _scene(False, fast=True)
    for index, frame, _ in observations:
        frame.driver_sample = _native_sample(index + 300)
    bound = shot["local_clubhead"]["frames"]
    prior_pose = RigidFrameTransform(
        cv.Rodrigues(np.array([3.06, -.15, .12]))[0],
        np.array([-52., 4., 455.]),
    )
    optics = profile.calibration
    dots = cv.projectPoints(
        prior_pose.apply(np.array(profile.marker_xyz_mm, dtype=float)),
        np.zeros(3), np.zeros(3), optics.camera_matrix, optics.distortion,
    )[0].reshape(-1, 2)
    raw = np.full((480, 640), 26, np.uint8)
    for x, y in np.rint(dots).astype(int):
        cv.circle(raw, (x, y), 2, 245, -1)
    observations.insert(0, (7, SimpleNamespace(image=raw, driver_sample=_native_sample(307)), False))
    bound.insert(0, {
        "index": 7, "observed": [True] * len(dots), "marker_evidence": ["observed"] * len(dots),
        "positions_px": dots.tolist(), "candidate_policy": "club_profile",
    })
    return profile, observations, report, shot


@pytest.mark.parametrize("defect", (None, "duplicate", "gap", "reacquired"))
def test_native_following_pose_obeys_original_evidence_gates(defect):
    from hashlib import sha256

    from test_real_shot_live_metric import _native_sample

    from openflight.camera.contact_pose_path_review import review_native_contact_pose_path
    from openflight.camera.real_shot_marker_profile import GEOMETRIC_REACQUISITION

    profile, observations, report, shot = _native_path()
    _, third, _ = observations.pop(0)
    third.driver_sample = _native_sample(311 if defect == "gap" else 310)
    if defect == "duplicate":
        third.image = observations[-1][1].image.copy()
    observations.append((10, third, False))
    poses = shot["local_clubhead"]["frames"]
    annotation = poses.pop(0)
    annotation["index"] = 10
    if defect == "reacquired":
        annotation["candidate_policy"] = GEOMETRIC_REACQUISITION
    poses.append(annotation)
    args = (profile, observations, report, shot)
    if defect is not None:
        with pytest.raises(ValueError, match="independent|consecutive"):
            review_native_contact_pose_path(*args, neighbor="following")
    else:
        result = review_native_contact_pose_path(*args, neighbor="following")
        assert result.frame_indexes == (8, 9, 10)
        assert result.delivery_sequences == (308, 309, 310)
        assert result.original_luma_sha256 == tuple(
            sha256(frame.image.tobytes()).hexdigest() for _, frame, _ in observations
        )
        assert result.comparison.baseline is not None
        assert result.comparison.sensor_contact_time_known is False


def test_native_pose_comparison_holds_original_metric_path_separate():
    from hashlib import sha256

    from openflight.camera.contact_pose_path_review import review_native_contact_pose_path
    from openflight.camera.real_shot_live_metric import estimate_live_metric

    inputs = _native_path()
    baseline = estimate_live_metric(*inputs, native_media_foundation=True)
    result = review_native_contact_pose_path(*inputs)
    assert result.frame_indexes == (7, 8, 9)
    assert result.delivery_sequences == (307, 308, 309)
    assert result.original_luma_sha256 == tuple(
        sha256(frame.image.tobytes()).hexdigest() for _, frame, _ in inputs[1]
    )
    assert result.comparison.baseline.x_mm == baseline["impact"]["x_mm"]
    assert result.comparison.baseline.y_mm == baseline["impact"]["y_mm"]
    assert estimate_live_metric(*inputs, native_media_foundation=True) == baseline


@pytest.mark.parametrize("problem", ("duplicate", "delivery_gap", "reacquired"))
def test_native_third_pose_does_not_replace_missing_independent_evidence(problem):
    from test_real_shot_live_metric import _native_sample

    from openflight.camera.contact_pose_path_review import review_native_contact_pose_path
    from openflight.camera.real_shot_marker_profile import GEOMETRIC_REACQUISITION

    inputs = _native_path()
    _, observations, _, shot = inputs
    prior = observations[0][1]
    if problem == "duplicate":
        prior.image = observations[1][1].image.copy()
    elif problem == "delivery_gap":
        prior.driver_sample = _native_sample(306)
    else:
        shot["local_clubhead"]["frames"][0]["candidate_policy"] = GEOMETRIC_REACQUISITION
    with pytest.raises(ValueError, match="independent|consecutive"):
        review_native_contact_pose_path(*inputs)


def test_between_tangency_samples_the_face_can_cross_its_measured_outline():
    from openflight.camera.contact_pose_path_review import review_contact_pose_path
    from openflight.camera.real_shot_metric import ContactHypothesis

    profile, before, _ = scene(outgoing_x=0.)
    # Gap = 4 - 8s. The old samples at s = 7/16, 1/2, 9/16 are
    # inside the face, but the quadratic at s = 17/32 crosses its toe.
    def pose_at(phase):
        contact_x = 40.02 - 64 * (phase - 17 / 32)**2
        return RigidFrameTransform(np.eye(3), np.array([-contact_x, 0., 426 + 8 * phase]))

    comparison = review_contact_pose_path(
        profile, pose_at(-1),
        ContactHypothesis(pose_at(0), before.ball_center_camera_mm),
        ContactHypothesis(pose_at(1), before.ball_center_camera_mm),
    )
    assert comparison.baseline is not None
    assert comparison.three_pose is None
    assert comparison.three_pose_reason == "outline_or_phase_sensitivity"


def test_samples_between_nominal_and_band_edges_contribute_to_radial_bounds():
    from openflight.camera.real_shot_live_metric import solve_live_contact_bracket

    profile, before, after = scene(outgoing_x=0., offset_x=.25, approach=(4., 0., 4.))
    end = [(hyp.camera_from_face, hyp.ball_center_camera_mm) for hyp in (before, after)]
    impact = solve_live_contact_bracket(profile, *end)
    assert impact is not None
    assert impact.x_mm == pytest.approx(.25, abs=1e-6)
    assert impact.radial_bounds_mm[0] == pytest.approx(0., abs=1e-6)


def test_following_rotation_across_the_before_pose_branch_withholds_only_the_comparison():
    from openflight.camera.contact_pose_path_review import review_contact_pose_path
    from openflight.camera.real_shot_metric import ContactHypothesis

    profile, before, after = scene(outgoing_x=0., approach=(0., 0., 4.))
    left = before.camera_from_face
    right = after.camera_from_face

    def pose_at(degrees, position):
        step, _ = cv.Rodrigues(np.array([0., 0., np.deg2rad(degrees)]))
        return RigidFrameTransform(left.rotation @ step, position)

    end = ContactHypothesis(pose_at(145, right.translation_mm), after.ball_center_camera_mm)
    following_xyz = 2 * right.translation_mm - left.translation_mm
    broad = review_contact_pose_path(
        profile, pose_at(-145, following_xyz), before, end, neighbor="following",
    )
    assert broad.baseline is not None
    assert broad.three_pose is None
    assert "single local orientation branch" in broad.three_pose_reason

    same_branch = review_contact_pose_path(
        profile, pose_at(155, following_xyz), before, end, neighbor="following",
    )
    assert same_branch.three_pose is not None
    nearer = review_contact_pose_path(
        profile, pose_at(-145, 2 * left.translation_mm - right.translation_mm), before, end,
    )
    assert nearer.three_pose is not None
