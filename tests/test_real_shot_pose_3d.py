"""Known geometric fixtures for the calibrated pose/rim primitives."""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.checkerboard_calibration import CheckerboardCalibration
from openflight.camera.real_shot_pose_3d import (
    estimate_bound_ball_position,
    solve_bound_landmark_pose,
)
from openflight.camera.synthetic_face_landmark_pose import AmbiguousLandmarkPose

SIZE = (640, 480)
CAL = CheckerboardCalibration(
    SIZE, np.array([[650., 0, 320.], [0, 645., 240.], [0, 0, 1]]),
    np.array([-.12, .02, .002, -.003, .0]), .12, (.2, .15, .16),
)
LANDMARKS = np.array([[-41, -21], [40, -20], [39, 21], [-36, 20], [5, 15]])
ROTATION = cv.Rodrigues(np.array([.22, -.28, .17]))[0] @ np.diag([1., -1., -1.])
TRANSLATION = np.array([27., -11., 430.])
OPTIONS = dict(image_size=SIZE, max_rms_px=.5, min_margin_px=.1)


def _project(xyz, rotation=ROTATION, translation=TRANSLATION):
    return cv.projectPoints(
        xyz, cv.Rodrigues(rotation)[0], translation, CAL.camera_matrix, CAL.distortion,
    )[0].reshape(-1, 2)


@pytest.mark.parametrize("depths", [
    [0, 0, 0, 0, 0],
    [0, 0, 0, 4, 5],
    [0, 0, 0, 4],
])
def test_known_3d_pose_from_measured_correspondences_even_when_fifth_is_hidden(depths):
    xyz = np.column_stack((LANDMARKS[:len(depths)], depths)).astype(float)
    solved = solve_bound_landmark_pose(CAL, xyz, _project(xyz), **OPTIONS)
    np.testing.assert_allclose(solved.camera_from_face.rotation, ROTATION, atol=1e-6)
    np.testing.assert_allclose(solved.camera_from_face.translation_mm, TRANSLATION, atol=1e-5)
    assert solved.rms_px < 1e-5
    assert solved.physically_validated is False


def test_known_pose_on_offset_tilted_calibration_plane():
    z = 2.5 + .12 * LANDMARKS[:, 0] + .04 * LANDMARKS[:, 1]
    xyz = np.column_stack((LANDMARKS, z)).astype(float)
    solved = solve_bound_landmark_pose(CAL, xyz, _project(xyz), **OPTIONS)
    np.testing.assert_allclose(solved.camera_from_face.translation_mm, TRANSLATION, atol=1e-5)
    np.testing.assert_allclose(solved.camera_from_face.rotation, ROTATION, atol=1e-6)


def test_distant_planar_ambiguity_fails_closed():
    xyz = np.column_stack((LANDMARKS, np.zeros(len(LANDMARKS)))).astype(float)
    rotation = cv.Rodrigues(np.array([.02, .04, .1]))[0] @ np.diag([1., -1., -1.])
    pixels = _project(xyz, rotation, np.array([0., 0., 2100.]))
    with pytest.raises(AmbiguousLandmarkPose, match="ambiguous") as refused:
        solve_bound_landmark_pose(CAL, xyz, pixels, **OPTIONS)
    assert 0 <= refused.value.best_rms_px < 1e-5


def test_wrong_associations_fail_reprojection():
    xyz = np.column_stack((LANDMARKS, [0, -3, -6, -8, 2])).astype(float)
    pixels = _project(xyz)
    pixels[-1] += 12.
    with pytest.raises(ValueError, match="reprojection"):
        solve_bound_landmark_pose(CAL, xyz, pixels, **OPTIONS)


def test_duplicate_degenerate_and_inadequate_points():
    xyz = np.column_stack((LANDMARKS, np.zeros(len(LANDMARKS)))).astype(float)
    pixels = _project(xyz)
    with pytest.raises(ValueError, match="four"):
        solve_bound_landmark_pose(CAL, xyz[:3], pixels[:3], **OPTIONS)
    pixels[-1] = pixels[0]
    with pytest.raises(ValueError, match="distinct"):
        solve_bound_landmark_pose(CAL, xyz, pixels, **OPTIONS)
    xyz = np.column_stack((np.arange(5), np.zeros((5, 2)))).astype(float)
    with pytest.raises(ValueError, match="spread"):
        solve_bound_landmark_pose(CAL, xyz, _project(xyz), **OPTIONS)


def _rim(center, radius, angles):
    distance = np.linalg.norm(center)
    axis = center / distance
    right = np.cross([0, 1, 0], axis)
    right /= np.linalg.norm(right)
    down = np.cross(axis, right)
    alpha = np.arcsin(radius / distance)
    rays = np.cos(alpha) * axis + np.sin(alpha) * (
        np.cos(angles)[:, None] * right + np.sin(angles)[:, None] * down
    )
    return cv.projectPoints(
        rays, np.zeros(3), np.zeros(3), CAL.camera_matrix, CAL.distortion,
    )[0].reshape(-1, 2)


def test_bound_ball_rim_uses_angular_range_and_rejects_limited_arc():
    center, radius = np.array([25., -38., 500.]), 21.3
    angles = np.linspace(0, 2*np.pi, 16, endpoint=False)
    options = dict(image_size=SIZE, radius_mm=radius, max_residual_rad=.0005)
    ball = estimate_bound_ball_position(CAL, _rim(center, radius, angles), **options)
    np.testing.assert_allclose(ball.center_camera_mm, center, atol=1e-5)
    with pytest.raises(ValueError, match="rim"):
        estimate_bound_ball_position(CAL, _rim(center, radius, angles[:6]), **options)


def test_nonplanar_depth_does_not_make_distant_orientation_observable():
    xyz = np.column_stack((LANDMARKS[:4], [0, 0, 0, 2])).astype(float)
    rotation = cv.Rodrigues(np.array([.02, .04, .1]))[0] @ np.diag([1., -1., -1.])
    pixels = _project(xyz, rotation, np.array([0., 0., 2100.]))
    with pytest.raises(AmbiguousLandmarkPose, match="ambiguous") as refused:
        solve_bound_landmark_pose(CAL, xyz, pixels, **OPTIONS)
    assert 0 <= refused.value.best_rms_px < 1e-5
