"""Ray ordering tests for a separately prepared face and sphere hypothesis."""

from dataclasses import replace

import numpy as np
import pytest
from test_real_shot_live_metric_profile import _setup

from openflight.camera.planar_face_occlusion_review import review_planar_face_depth
from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile
from openflight.camera.rigid_frame import RigidFrameTransform


def _scene(curved=False):
    profile = prepare_live_metric_profile(*_setup(curved))
    return replace(profile, outline_xy_mm=((-10, -14), (10, -14), (10, 14), (-10, 14)))


def _review(depth, *, profile=None, points=((320, 240), (343, 240), (420, 240))):
    pose = RigidFrameTransform(np.diag([1., -1., -1.]), np.array([0., 0., depth]))
    return review_planar_face_depth(
        profile or _scene(), pose, np.array([0., 0., 410.]), points,
        depth_margin_mm=2., outline_margin_mm=.5,
    )


def test_face_contains_only_supported_nearer_rays_not_the_whole_search_area():
    value = _review(370.)
    assert value.ray_statuses == (
        "face_ahead_in_model", "outside_face_outline", "outside_ball_sphere_model",
    )
    assert value.face_ahead_count == 1
    assert value.physically_validated is False
    assert value.observed_occlusion is False


@pytest.mark.parametrize("depth,outcome", [
    (388., "depth_order_unresolved"),
    (405., "depth_order_unresolved"),
    (435., "ball_ahead_in_model"),
])
def test_depth_margin_prevents_circular_clearing_of_uncertain_edge(depth, outcome):
    result = _review(depth, points=((320, 240),))
    assert result.ray_statuses == (outcome,)
    assert result.face_ahead_count == 0


def test_a_curved_clubface_cannot_be_assumed_planar():
    with pytest.raises(ValueError, match="planar"):
        _review(370., profile=_scene(True))


@pytest.mark.parametrize("tilt", (0., .3, -.25))
def test_curved_bulge_changes_depth_order_instead_of_using_the_tangent_plane(tilt):
    import cv2 as cv

    from openflight.camera.planar_face_occlusion_review import review_club_face_depth

    profile = _scene(True)
    profile = replace(
        profile,
        outline_xy_mm=((-50., -35.), (50., -35.), (50., 35.), (-50., 35.)),
        face=replace(profile.face, bulge_radius_mm=70., roll_radius_mm=95.),
    )
    tilt_rotation = cv.Rodrigues(np.array([0., tilt, .12 * tilt]))[0]  # pylint: disable=no-member
    pose = RigidFrameTransform(tilt_rotation @ np.diag([1., -1., -1.]), np.array([0., 0., 385.]))
    # Independently construct one point on this model, facing the camera.
    x, y = 35., 7.
    sag = np.sqrt(70.**2 - x**2) - 70. + np.sqrt(95.**2 - y**2) - 95.
    point = pose.apply(np.array([[x, y, sag]]))
    optics = profile.calibration
    pixels = cv.projectPoints(  # pylint: disable=no-member
        point, np.zeros(3), np.zeros(3), optics.camera_matrix, optics.distortion,
    )[0].reshape(-1, 2)
    distance = np.linalg.norm(point)
    direction = point[0] / distance

    def outcome(delta):
        return review_club_face_depth(
            profile, pose, direction * (distance + profile.ball_radius_mm + delta), pixels,
            depth_margin_mm=2., outline_margin_mm=.5,
        )

    assert outcome(1.).ray_statuses == ("depth_order_unresolved",)
    prior = direction * (distance + profile.ball_radius_mm + 1.)
    planar_profile = replace(profile, face=_scene().face)
    assert review_planar_face_depth(
        planar_profile, pose, prior, pixels, depth_margin_mm=2., outline_margin_mm=.5,
    ).face_ahead_count == 1
    assert outcome(6.).ray_statuses == ("face_ahead_in_model",)
    assert outcome(-2 * profile.ball_radius_mm - 6.).ray_statuses == ("ball_ahead_in_model",)
    assert outcome(6.).observed_occlusion is outcome(6.).physically_validated is False


def test_curved_review_rejects_missing_or_unusable_curvature_instead_of_assuming_plane():
    from openflight.camera.planar_face_occlusion_review import review_club_face_depth

    profile = _scene(True)
    pose = RigidFrameTransform(np.diag([1., -1., -1.]), np.array([0., 0., 370.]))
    for radius, reason in ((None, "both radii"), (8., "exceeds curvature")):
        altered = replace(profile, face=replace(profile.face, bulge_radius_mm=radius))
        with pytest.raises(ValueError, match=reason):
            review_club_face_depth(
                altered, pose, (0., 0., 410.), ((320, 240),),
                depth_margin_mm=2., outline_margin_mm=.5,
            )
