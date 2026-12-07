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


def test_synthetic_sphere_depth_comparison_uses_visible_arc_without_promoting_it():
    from openflight.camera.real_shot_pose_3d import estimate_bound_ball_position

    image, inputs = _scene()
    profile = replace(inputs["profile"], ball_radius_mm=21.35)
    inputs["profile"] = profile
    cam = profile.calibration
    fx, fy = cam.camera_matrix[0, 0], cam.camera_matrix[1, 1]
    cx, cy = inputs["center_xy_px"]
    radius_px = inputs["radius_px"]
    true_depth = profile.ball_radius_mm * np.hypot(fx / radius_px, 1.)
    inputs["independent_ball_center_mm"] = (0., 0., true_depth)
    yy, xx = np.indices(image.shape)
    d = np.hypot(xx - cx, (yy - cy) * fx / fy)
    image = np.rint(28 + 164 * np.clip(.5 + (radius_px - d) / 2, 0, 1)).astype(np.uint8)
    image[inputs["independently_observed_mask"]] = 220
    result = review_planar_face_partial_rim(image, **inputs)
    refined = result.candidate.subpixel
    assert refined is not None
    options = dict(image_size=cam.image_size, radius_mm=21.35, max_residual_rad=.003)
    raw = estimate_bound_ball_position(cam, result.candidate.samples_xy_px, **options)
    interpolated = estimate_bound_ball_position(
        cam, [sample.interpolated_xy_px for sample in refined.edges], **options,
    )
    assert abs(interpolated.center_camera_mm[2] - true_depth) < .3
    assert abs(interpolated.center_camera_mm[2] - true_depth) < abs(raw.center_camera_mm[2] - true_depth)
    assert result.physically_validated is False


def test_curved_surface_can_corroborate_only_a_separately_observed_partial_rim():
    from openflight.camera.planar_face_rim_review import review_club_face_partial_rim

    image, inputs = _scene(curved=True)
    mask = inputs["independently_observed_mask"]
    candidate = review_club_face_partial_rim(image, **inputs)
    assert 20 <= len(candidate.candidate.samples_xy_px)
    assert all(not mask[y, x] for x, y in candidate.candidate.samples_xy_px)
    assert candidate.physically_validated is False
    inputs["independently_observed_mask"] = np.zeros_like(mask)
    with pytest.raises(ValueError, match="known-occlusion"):
        review_club_face_partial_rim(image, **inputs)


def test_dark_support_pixels_cannot_come_from_uncorroborated_foreground():
    image, inputs = _scene()
    yy, xx = np.indices(image.shape)
    cx, cy = inputs["center_xy_px"]
    camera = inputs["profile"].calibration.camera_matrix
    distance = np.hypot(xx - cx, (yy - cy) * camera[0, 0] / camera[1, 1])
    # On the opposite side of the projected clubface, independently identified
    # foreground covers the second dark pixel of several otherwise clean rays.
    # A contour center or two-pixel interpolation check alone misses this.
    foreground = (xx < cx - 8) & (26.4 < distance) & (distance < 28.5)
    inputs["independently_observed_mask"] |= foreground
    with pytest.raises(ValueError, match="not enough stable|unexplained gap"):
        review_planar_face_partial_rim(image, **inputs)
