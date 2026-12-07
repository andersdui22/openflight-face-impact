"""Supersampled known spheres, no use of owner frames or physical accuracy labels."""

from itertools import product

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.checkerboard_calibration import CheckerboardCalibration
from openflight.camera.real_shot_live_optical import live_optical_rim
from openflight.camera.real_shot_pose_3d import estimate_bound_ball_position
from openflight.camera.subpixel_optical_rim import review_subpixel_optical_rim

# pylint: disable=no-member

RADIUS_MM = 21.35
SIZE = 640, 480
OPTICS = CheckerboardCalibration(
    SIZE, np.array([[650., 0, 320.], [0, 645., 240.], [0, 0, 1.]]),
    np.array([-.10, .02, .001, -.003, 0.]), .12, (.2, .15, .16),
)


def render_sphere(depth=750., phase=(.2, .6), contrast=150, blur=0.):
    center = np.array([38. + phase[0] * depth / 650., -21. + phase[1] * depth / 645., depth])
    axis = center / np.linalg.norm(center)
    right = np.cross((0., 1., 0.), axis)
    right /= np.linalg.norm(right)
    down = np.cross(axis, right)
    angles = np.linspace(0, 2 * np.pi, 256, endpoint=False)
    alpha = np.arcsin(RADIUS_MM / np.linalg.norm(center))
    rays = np.cos(alpha) * axis + np.sin(alpha) * (
        np.cos(angles)[:, None] * right + np.sin(angles)[:, None] * down
    )
    polygon = cv.projectPoints(
        rays, np.zeros(3), np.zeros(3), OPTICS.camera_matrix, OPTICS.distortion,
    )[0].reshape(-1, 2)
    origin = np.floor(polygon.min(axis=0)).astype(int) - 8
    width, height = np.ceil(polygon.max(axis=0)).astype(int) - origin + 9
    scale = 16
    canvas = np.zeros((height * scale, width * scale), dtype=np.uint8)
    signed_pixels = np.rint((polygon - origin + .5) * scale - .5).astype(np.int32)
    cv.fillConvexPoly(canvas, signed_pixels, contrast)
    pixels = cv.resize(canvas, (width, height), interpolation=cv.INTER_AREA) + 32
    x0, y0 = origin
    image = np.full(SIZE[::-1], 32, dtype=np.uint8)
    image[y0:y0 + height, x0:x0 + width] = pixels
    if blur:
        image = cv.GaussianBlur(image, (0, 0), blur)
    estimate = (polygon.min(axis=0) + polygon.max(axis=0)) / 2
    radius = float(np.mean(np.ptp(polygon, axis=0)) / 2)
    return image, dict(zip(("x", "y"), map(float, estimate), strict=True)), radius, center


def _fit(pixels):
    return estimate_bound_ball_position(
        OPTICS, pixels, image_size=SIZE, radius_mm=RADIUS_MM, max_residual_rad=.003,
    ).center_camera_mm


def test_native_mid_level_refinement_reduces_depth_bias_across_fixed_fixture_suite():
    before, after = [], []
    for depth, phase, contrast, blur in product(
        (530., 820., 1080.), ((.13, .31), (.49, .68), (.8, .91)), (64, 170), (0., .6),
    ):
        image, track, radius, center = render_sphere(depth, phase, contrast, blur)
        review = review_subpixel_optical_rim(image, track, radius)
        baseline = live_optical_rim(image, track, radius)
        np.testing.assert_array_equal(review.original_samples_xy_px, baseline.samples_xy_px)
        before.append(abs(_fit(baseline.samples_xy_px)[2] - center[2]))
        after.append(abs(_fit(review.interpolated_samples_xy_px)[2] - center[2]))
        assert not review.physically_validated
        assert np.max(np.linalg.norm(
            review.interpolated_samples_xy_px - review.original_samples_xy_px, axis=1,
        )) <= 1.5
    assert np.median(after) < .4 * np.median(before)
    assert max(after) < max(before)


@pytest.mark.parametrize("negative", ["occlusion", "clipped", "competing", "low_contrast"])
def test_cannot_restore_an_original_rim_that_fails_baseline_gates(negative):
    image, track, radius, _ = render_sphere(contrast=14 if negative == "low_contrast" else 170)
    x, y = round(track["x"]), round(track["y"])
    if negative == "occlusion":
        image[y - 25:y + 25, x + 3:x + 25] = 32
    elif negative == "clipped":
        image[image > 120] = 255
    elif negative == "competing":
        cv.circle(image, (x + 16, y + 6), 7, 230, thickness=-1)
    with pytest.raises(ValueError) as baseline:
        live_optical_rim(image, track, radius)
    with pytest.raises(ValueError) as refinement:
        review_subpixel_optical_rim(image, track, radius)
    assert str(refinement.value) == str(baseline.value)


def test_known_occlusion_cannot_be_filled_even_on_visually_closed_contour():
    image, track, radius, _ = render_sphere()
    mask = np.zeros_like(image, dtype=bool)
    mask[round(track["y"]), round(track["x"])] = True
    with pytest.raises(ValueError, match="known occlusion"):
        review_subpixel_optical_rim(image, track, radius, exclusion_mask=mask)


def test_clipped_edge_sample_cannot_be_subpixel_refined_even_if_full_gate_passes():
    image, track, radius, _ = render_sphere()
    original = live_optical_rim(image, track, radius)
    x, y = map(int, original.samples_xy_px[7])
    changed = image.copy()
    changed[y, x] = 255
    # The closed rim is not dominated by saturation; the pixel stencil still is invalid.
    assert live_optical_rim(changed, track, radius).clipped_interior_fraction < .01
    with pytest.raises(ValueError, match="clipped original pixels"):
        review_subpixel_optical_rim(changed, track, radius)


def test_refinement_does_not_skip_one_conflicting_or_too_weak_crossing():
    from openflight.camera.subpixel_optical_rim import _find_crossings

    originals = np.zeros((2, 6, 2))
    clean = [170, 140, 110, 90, 60, 35]
    revisit = [170, 140, 98, 102, 60, 35]
    marginal = [170, 140, 101, 98, 60, 35]
    with pytest.raises(ValueError, match="one stable"):
        _find_crossings(np.array([clean, revisit]), originals, 100)
    with pytest.raises(ValueError, match="local edge contrast"):
        _find_crossings(np.array([clean, marginal]), originals, 100)


def test_motion_smeared_outline_is_not_rescued_by_subpixel_interpolation():
    image, track, radius, _ = render_sphere(depth=1000.)
    kernel = np.full((1, 21), 1 / 21)
    blurred = cv.filter2D(image, -1, kernel)
    with pytest.raises(ValueError) as baseline:
        live_optical_rim(blurred, track, radius)
    with pytest.raises(ValueError) as refinement:
        review_subpixel_optical_rim(blurred, track, radius)
    assert str(refinement.value) == str(baseline.value)


@pytest.mark.parametrize("kind", ("clipped", "masked"))
def test_unused_adjacent_pixel_does_not_invalidate_integer_row_rim_sample(kind):
    from openflight.camera.subpixel_optical_rim import _interpolated_luminance

    image = np.full((5, 6), 32, dtype=np.uint8)
    image[2, 2:4] = [170, 90]
    mask = np.zeros_like(image, dtype=bool)
    if kind == "clipped":
        image[3, 2] = 255
    else:
        mask[3, 2] = True
    # The lower row has exactly zero weight for this horizontal sample.
    horizontal = np.array([[[2.5, 2.]]])
    np.testing.assert_array_equal(_interpolated_luminance(image, horizontal, 250, mask), [[130.]])
    using_lower_row = np.array([[[2.5, 2.01]]])
    with pytest.raises(ValueError, match="clipped|exclusion"):
        _interpolated_luminance(image, using_lower_row, 250, mask)


def test_subpixel_solves_the_bilinear_intensity_at_the_midpoint_crossing():
    from openflight.camera.subpixel_optical_rim import _find_crossings, _interpolated_luminance

    image = np.full((6, 6), 30, dtype=np.uint8)
    image[2:4, 2:4] = [[180, 100], [130, 90]]
    positions = np.array([[[2., 2.], [2.5, 2.5], [2.9, 2.9]]])

    def sample(points):
        return _interpolated_luminance(image, points, 250, None)

    values = sample(positions)
    actual = _find_crossings(values, positions, 120, sample=sample)
    # Along the diagonal the original four pixels yield 180 - 130t + 40t².
    expected = 2 + (130 - np.sqrt(130**2 - 4 * 40 * 60)) / 80
    np.testing.assert_allclose(actual, [[expected, expected]], atol=2e-5, rtol=0)
    assert sample(actual)[0] == pytest.approx(120, abs=.002)
    assert np.linalg.norm(actual - _find_crossings(values, positions, 120)) > .01
