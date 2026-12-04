import cv2 as cv
import numpy as np
import pytest

from openflight.camera.checkerboard_calibration import CheckerboardCalibration
from openflight.camera.real_shot_planar_scale import project_planar_marker_reference


@pytest.fixture
def example():
    camera = np.array([[550, 0, 320], [0, 550, 240], [0, 0, 1]], dtype=float)
    distortion = np.array([-.11, .04, .002, -.004, 0])
    calibration = CheckerboardCalibration((640, 480), camera, distortion, 0.1, (0.2,))
    fit = [[0, 0], [100, 0], [0, 70], [100, 70], [50, 0], [50, 70]]
    held = [[25, 30], [65, 20], [75, 58]]
    dots = [[17, 26], [80, 29], [21, 54], [72, 58], [50, 24]]

    def pixels(coords):
        points = np.column_stack((coords, np.zeros(len(coords)))).astype(float)
        return cv.projectPoints(
            points, np.array([.22, -.31, .12]), np.array([-48., -35., 320.]), camera, distortion
        )[0].reshape(-1, 2)

    return calibration, dots, pixels, {
        "fit_pixels_px": pixels(fit), "fit_board_mm": fit,
        "validation_pixels_px": pixels(held), "validation_board_mm": held,
    }


def test_distorted_and_tilted_plane_recovers_model_millimetres(example):
    calibration, dots, pixels, kwargs = example
    scale = project_planar_marker_reference(calibration, pixels(dots), **kwargs)
    np.testing.assert_allclose(scale["marker_xy_mm"], dots, atol=0.001)
    assert scale["validation_rms_mm"] < 0.001
    assert scale["marker_distances_mm"][0]["distance_mm"] == pytest.approx((63**2 + 3**2)**.5)
    assert scale["physically_validated"] is False
    assert "assumes_coplanarity" in scale["evidence_class"]


def test_rejects_bad_holdout_and_reused_correspondences(example):
    calibration, dots, pixels, kwargs = example
    wrong = {**kwargs, "validation_board_mm": [[30, 30], [65, 20], [75, 58]]}
    with pytest.raises(ValueError, match="Held-out"):
        project_planar_marker_reference(calibration, pixels(dots), **wrong)
    reused = {**kwargs, "validation_board_mm": [[0, 0], [65, 20], [75, 58]]}
    with pytest.raises(ValueError, match="distinct"):
        project_planar_marker_reference(calibration, pixels(dots), **reused)


def test_rejects_extrapolation_and_near_collinear_reference(example):
    calibration, dots, pixels, kwargs = example
    with pytest.raises(ValueError, match="extrapolate"):
        project_planar_marker_reference(calibration, pixels([[-5, 20], *dots[1:]]), **kwargs)
    degenerate = [[0, 10], [10, 10], [20, 10], [30, 10], [40, 10], [50, 10]]
    with pytest.raises(ValueError, match="degenerate"):
        project_planar_marker_reference(
            calibration, pixels(dots),
            **{**kwargs, "fit_pixels_px": pixels(degenerate), "fit_board_mm": degenerate},
        )
