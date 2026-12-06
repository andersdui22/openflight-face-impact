"""Known synthetic projected sphere and independent foreground observations."""

from dataclasses import replace

import numpy as np
import pytest
from test_real_shot_live_metric_profile import _setup

from openflight.camera.planar_face_rim_review import review_planar_face_partial_rim
from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile
from openflight.camera.rigid_frame import RigidFrameTransform


def _scene(curved=False, face_depth=None):
    profile = prepare_live_metric_profile(*_setup(curved))
    profile = replace(
        profile, outline_xy_mm=((-18., -45.), (45., -45.), (45., 45.), (-18., 45.)),
    )
    optics = profile.calibration
    fx, fy = optics.camera_matrix[0, 0], optics.camera_matrix[1, 1]
    cx, cy = optics.camera_matrix[:2, 2]
    assert curved or not np.any(optics.distortion)
    yy, xx = np.indices(optics.image_size[::-1])
    pixel_radius = 25.
    ball_depth = profile.ball_radius_mm * np.hypot(fx / pixel_radius, 1)
    if face_depth is None:
        face_depth = ball_depth - 2 * profile.ball_radius_mm
    # Analytic spherical silhouette plus a plate to the right in a separate render.
    distance = np.hypot(xx - cx, (yy - cy) * fx / fy)
    mask = xx > cx + 16
    image = np.where(distance <= pixel_radius, 165, 28).astype(np.uint8)
    image[mask] = 220
    pose = RigidFrameTransform(
        np.diag([1., -1., -1.]), np.array([18. + 13. * face_depth / fx, 0., face_depth]),
    )
    return image, dict(
        profile=profile, camera_from_face=pose, independent_ball_center_mm=(0., 0., ball_depth),
        center_xy_px=(cx, cy), radius_px=pixel_radius, independently_observed_mask=mask,
        thresholds=(75, 110, 142), clip_level=250, depth_margin_mm=2., outline_margin_mm=.5,
    )


def test_review_reports_only_original_visible_rim_pixels():
    image, inputs = _scene()
    original = image.copy()
    result = review_planar_face_partial_rim(image, **inputs)
    edge = result.candidate
    mask = inputs["independently_observed_mask"]
    assert edge.fitted_center_xy_px == pytest.approx(inputs["center_xy_px"], abs=1.)
    assert edge.fitted_radius_px == pytest.approx(25., abs=1.)
    assert edge.angular_span_deg >= 210.
    assert 20 <= len(edge.samples_xy_px)
    assert 0 < result.corroborated_mask_pixel_count < result.reviewed_mask_pixel_count
    assert result.physically_validated is False
    assert all(not mask[y, x] and image[y, x] == 165 for x, y in edge.samples_xy_px)
    np.testing.assert_array_equal(image, original)


def test_darkness_and_depth_order_alone_cannot_deliver_a_candidate():
    image, inputs = _scene()
    inputs["independently_observed_mask"][:] = False
    with pytest.raises(ValueError, match="independent known-occlusion"):
        review_planar_face_partial_rim(image, **inputs)


def test_depth_reversal_with_same_original_mask_and_pixels_is_withheld():
    image, inputs = _scene()
    depth = inputs["independent_ball_center_mm"][2] + 50.
    _, reversed_inputs = _scene(face_depth=depth)
    inputs["camera_from_face"] = reversed_inputs["camera_from_face"]
    with pytest.raises(ValueError, match="lacks independent near-face support"):
        review_planar_face_partial_rim(image, **inputs)


def test_observed_gap_outside_corroborated_geometry_stays_unexplained():
    image, inputs = _scene()
    yy, xx = np.indices(image.shape)
    cx, cy = inputs["center_xy_px"]
    unexplained = (abs(xx - cx) < 14) & (yy < cy)
    image[unexplained] = 28
    inputs["independently_observed_mask"] |= unexplained
    with pytest.raises(ValueError, match="not enough stable|unexplained gap"):
        review_planar_face_partial_rim(image, **inputs)


def test_no_planar_assumption_for_driver_and_no_use_of_resized_luma():
    image, inputs = _scene(curved=True)
    with pytest.raises(ValueError, match="planar"):
        review_planar_face_partial_rim(image, **inputs)
    inputs["independently_observed_mask"] = inputs["independently_observed_mask"][1:, :]
    with pytest.raises(ValueError, match="match calibrated optics"):
        review_planar_face_partial_rim(image[1:, :], **inputs)
