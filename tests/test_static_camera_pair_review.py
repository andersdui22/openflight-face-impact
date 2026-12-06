"""Static geometric review on two synthetic cameras, not hardware evidence."""

from dataclasses import replace
from hashlib import sha256

import numpy as np
import pytest

from openflight.camera.checkerboard_calibration import Checkerboard, CheckerboardCalibration
from openflight.camera.rigid_frame import RigidFrameTransform
from openflight.camera.static_camera_pair_review import (
    StaticBoardImage,
    StaticBoardPair,
    StaticCameraOptics,
    review_static_camera_pair,
)

cv = pytest.importorskip("cv2")


@pytest.fixture
def scene():
    board = Checkerboard(7, 5, 15.)
    primary = StaticCameraOptics("elp", "nv12-640x480", "lens-a", CheckerboardCalibration(
        (640, 480), np.array([[620., 0, 320.], [0, 615., 240.], [0, 0, 1.]]),
        np.array([-.10, .02, .0002, -.0001, .0]), .12, (.12, .13, .14),
    ))
    overhead = StaticCameraOptics("overhead", "mjpg-1920x1080", "lens-b", CheckerboardCalibration(
        (1920, 1080), np.array([[1420., 0, 960.], [0, 1430., 540.], [0, 0, 1.]]),
        np.array([.04, -.01, -.0003, .0005, .0]), .1, (.11, .13, .14),
    ))
    truth = RigidFrameTransform(cv.Rodrigues(np.array([.15, -.22, .08]))[0],
                                np.array([-110., 50., 45.]))
    rng = np.random.default_rng(20261206)
    pairs = []
    rotations = ((.22, .13, .06), (.17, -.23, -.04), (-.18, .27, .12),
                 (.24, -.16, .09), (-.25, .17, -.18))
    for index, rotation in enumerate(rotations):
        a_from_board = RigidFrameTransform(cv.Rodrigues(np.array(rotation))[0],
            np.array([-50. + 8 * index, -43. + 7 * index, 560. + 35 * index]))
        views = []
        for camera, pose in ((primary, a_from_board), (overhead, truth.compose(a_from_board))):
            optics = camera.optics
            corners = cv.projectPoints(board.object_points().astype(float),
                cv.Rodrigues(pose.rotation)[0], pose.translation_mm,
                optics.camera_matrix, optics.distortion)[0].reshape(-1, 2)
            corners += rng.normal(0, .08, corners.shape)
            views.append(StaticBoardImage(
                camera.camera_id, camera.mode_id, camera.calibration_revision, optics.image_size,
                sha256(f"synthetic:{index}:{camera.camera_id}".encode()).hexdigest(), corners,
            ))
        pairs.append(StaticBoardPair(f"static-{index}", *views, True))
    return primary, overhead, board, tuple(pairs[:3]), tuple(pairs[3:]), truth


def _review(scene, **kwargs):
    a, b, board, fit, held, _ = scene
    opts = dict(primary=a, secondary=b, board=board, fit=fit, held_out=held,
                measured_pitch_confirmed=True)
    return review_static_camera_pair(**(opts | kwargs))


def test_two_different_optics_give_known_transform_and_review_only_result(scene):
    result = _review(scene)
    got, truth = result.secondary_from_primary, scene[-1]
    assert np.linalg.norm(got.translation_mm - truth.translation_mm) < .6
    cosine = (np.trace(got.rotation.T @ truth.rotation) - 1) / 2
    assert np.degrees(np.arccos(np.clip(cosine, -1, 1))) < .06
    assert np.linalg.det(got.rotation) == pytest.approx(1.)
    assert all(max(row.primary_rms_px, row.secondary_rms_px) < .25 for row in result.held_out)
    assert result.held_out[0].primary_frame_sha256 == scene[4][0].primary.frame_sha256
    assert result.primary_binding == ("elp", "nv12-640x480", "lens-a")
    assert result.secondary_binding == ("overhead", "mjpg-1920x1080", "lens-b")
    assert not result.physically_validated
    assert not result.exposure_sync_verified
    assert not result.eligible_for_live_impact


def test_reversed_camera_roles_invert_the_transform(scene):
    primary, overhead, board, fit, held, _truth = scene
    def reverse(rows):
        return tuple(replace(pair, primary=pair.secondary, secondary=pair.primary) for pair in rows)
    inverted = _review(scene, primary=overhead, secondary=primary, board=board,
                       fit=reverse(fit), held_out=reverse(held)).secondary_from_primary
    normal = _review(scene).secondary_from_primary
    composed = normal.compose(inverted)
    assert np.linalg.norm(composed.translation_mm) < 1e-4
    np.testing.assert_allclose(composed.rotation, np.eye(3), atol=1e-7)


@pytest.mark.parametrize(("field", "value", "message"), [
    ("camera_id", "elp", "does not match"),
    ("mode_id", "mjpg-720p60", "does not match"),
    ("calibration_revision", "old-cal", "does not match"),
    ("image_size", (960, 540), "dimensions must match"),
    ("frame_sha256", "untagged", "SHA-256"),
])
def test_bad_provenance_fails_before_fit(scene, field, value, message):
    first, second = scene[4]
    first = replace(first, secondary=replace(first.secondary, **{field: value}))
    with pytest.raises(ValueError, match=message):
        _review(scene, held_out=(first, second))


def test_body_freeze_and_corner_order_must_be_confirmed(scene):
    first, second = scene[4]
    with pytest.raises(ValueError, match="stationary board"):
        _review(scene, held_out=(replace(first, same_static_board_and_order_confirmed=False), second))
    with pytest.raises(ValueError, match="pitch was measured"):
        _review(scene, measured_pitch_confirmed=False)


def test_wrong_checkerboard_order_rejected_not_absorbed_into_fit(scene):
    first, second = scene[4]
    rotated_order = first.secondary.ordered_corners_px[::-1].copy()
    first = replace(first, secondary=replace(first.secondary, ordered_corners_px=rotated_order))
    with pytest.raises(ValueError, match="cross-camera board RMS exceeds"):
        _review(scene, held_out=(first, second))


@pytest.mark.parametrize("repeat_corners", [True, False])
def test_same_observation_cannot_qualify_as_holdout(scene, repeat_corners):
    fit_sample, first, second = scene[3][0], *scene[4]
    duplicate = ({"ordered_corners_px": fit_sample.primary.ordered_corners_px} if repeat_corners
                 else {"frame_sha256": fit_sample.primary.frame_sha256})
    first = replace(first, primary=replace(first.primary, **duplicate))
    with pytest.raises(ValueError, match="reused"):
        _review(scene, held_out=(first, second))


def test_cameras_must_differ_and_holdout_must_exist(scene):
    with pytest.raises(ValueError, match="distinct physical camera"):
        _review(scene, secondary=replace(scene[1], camera_id=scene[0].camera_id))
    with pytest.raises(ValueError, match="three fit and two held-out"):
        _review(scene, held_out=scene[4][:1])


def test_similar_board_poses_do_not_supply_independent_orientation(scene):
    first = scene[3][0]
    rows = [first]
    for i, sample in enumerate(scene[3][1:], start=1):
        a = replace(sample.primary, ordered_corners_px=first.primary.ordered_corners_px + i * .05)
        b = replace(sample.secondary, ordered_corners_px=first.secondary.ordered_corners_px + i * .05)
        rows.append(replace(sample, primary=a, secondary=b))
    with pytest.raises(ValueError, match="more variation"):
        _review(scene, fit=tuple(rows))
