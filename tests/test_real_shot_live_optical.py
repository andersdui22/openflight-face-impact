"""Exercise automatic raw-luma rim support for synthetic ball images."""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.real_shot_live_optical import live_optical_rim

# pylint: disable=no-member


def _image(level=155):
    image = np.full((180, 260), 28, np.uint8)
    cv.circle(image, (118, 79), 24, level, -1)
    return image


def test_closed_sharp_rim_is_corroborated_by_earlier_stationary_ball_size():
    result = live_optical_rim(_image(), {"x": 118.0, "y": 79.0}, 24.0)
    assert result.fitted_center_xy_px == pytest.approx((118, 79), abs=0.25)
    assert result.fitted_radius_px == pytest.approx(24, abs=1)
    assert len(result.samples_xy_px) >= 16
    assert result.status == "candidate_requires_optical_review"


def test_rejects_motion_blur_and_low_optical_contrast():
    with pytest.raises(ValueError, match="boundary|elongated|circular|radius"):
        live_optical_rim(cv.GaussianBlur(_image(), (39, 7), 12, 1.7), {"x": 118.0, "y": 79.0}, 24.0)
    with pytest.raises(ValueError, match="contrast"):
        live_optical_rim(_image(41), {"x": 118.0, "y": 79.0}, 24.0)


def test_refuses_saturation_or_merging_with_a_second_reflection():
    with pytest.raises(ValueError, match="clipped plateau"):
        live_optical_rim(_image(255), {"x": 118.0, "y": 79.0}, 24.0)
    merged = _image()
    cv.circle(merged, (151, 79), 19, 170, -1)
    with pytest.raises(
        ValueError, match="boundary|elongated|circular|radius|border|conflict|contrast"
    ):
        live_optical_rim(merged, {"x": 118.0, "y": 79.0}, 24.0)


def test_requires_independent_size_safe_region_and_matching_position():
    with pytest.raises(ValueError, match="independent stationary size"):
        live_optical_rim(_image(), {"x": 118.0, "y": 79.0}, None)
    with pytest.raises(ValueError, match="boundary"):
        live_optical_rim(_image(), {"x": 13.0, "y": 79.0}, 24.0)
    with pytest.raises(ValueError, match="corroborate"):
        live_optical_rim(_image(), {"x": 125.0, "y": 79.0}, 24.0)
