"""Known-center original-raster tests for subpixel marker localization."""

import numpy as np
import pytest

from openflight.camera.real_shot_tracking import marker_points
from openflight.camera.subpixel_marker import refine_observed_marker


def _spot(center, *, sigma=(1.15, 1.15), peak=175):
    yy, xx = np.indices((41, 47))
    return 17 + peak * np.exp(-0.5 * (((xx - center[0]) / sigma[0]) ** 2 + ((yy - center[1]) / sigma[1]) ** 2))


@pytest.mark.parametrize("x,y", [(22.37, 19.65), (22.66, 20.25), (22.5, 20.5), (21.75, 20.45)])
def test_resolves_fractional_position_from_raw_intensities(x, y):
    pixels = np.rint(_spot((x, y))).astype(np.uint8)
    seed = (round(x), round(y))
    refined = refine_observed_marker(pixels, seed)
    assert refined == pytest.approx((x, y), abs=0.025)
    assert np.linalg.norm(np.subtract(refined, (x, y))) < np.linalg.norm(np.subtract(seed, (x, y)))
    assert np.array_equal(pixels, np.rint(_spot((x, y))).astype(np.uint8))


@pytest.mark.parametrize("case", ["clipped", "blur", "double", "flat", "border", "foreign", "disc"])
def test_declines_insufficient_or_ambiguous_intensity_evidence(case):
    seed = (22, 20)
    if case == "clipped":
        values = _spot(seed, peak=340)
    elif case == "blur":
        values = _spot(seed, sigma=(2.0, 0.85))
    elif case == "double":
        values = _spot((21, 20), sigma=(0.8, 0.8)) + _spot((23.2, 20), sigma=(0.8, 0.8), peak=135) - 17
    elif case == "flat":
        values = np.full((41, 47), 17)
    elif case == "border":
        seed = (2, 2)
        values = _spot(seed)
    elif case == "disc":
        yy, xx = np.indices((41, 47))
        values = np.where((xx - 22)**2 + (yy - 20)**2 <= 5, 195, 17)
    else:
        values = _spot((23.6, 20))
    assert refine_observed_marker(np.clip(np.rint(values), 0, 255).astype(np.uint8), seed) is None


def test_refined_centres_improve_calibrated_pose_on_held_out_geometry():
    from test_real_shot_pose_3d import CAL, LANDMARKS, OPTIONS, SIZE, _project

    from openflight.camera.real_shot_pose_3d import solve_bound_landmark_pose

    model = np.column_stack((LANDMARKS, [0, -3, -6, -8, 2])).astype(float)
    expected = _project(model)
    yy, xx = np.indices(SIZE[::-1])
    raster = np.full(SIZE[::-1], 17.0)
    for x, y in expected:
        raster += 175 * np.exp(-0.5 * ((xx - x)**2 + (yy - y)**2) / 1.15**2)
    raster = np.rint(raster).astype(np.uint8)
    detected = marker_points(raster, None, mask_radius_margin=None, marker_threshold=45)
    assert len(detected) == len(expected)
    # This fixture knows the physical correspondences. The refiner does not assign them.
    seeds = np.asarray([min(detected, key=lambda dot: np.linalg.norm(dot - point)) for point in expected])
    assert len({tuple(seed) for seed in seeds}) == len(expected)
    refined = [refine_observed_marker(raster, point) for point in seeds]
    assert all(point is not None for point in refined)
    holdout = np.array([[-32., 12., 3.], [25., 16., 1.], [0., -13., 5.]])
    rms = []
    for points in (seeds, refined):
        pose = solve_bound_landmark_pose(CAL, model, points, **OPTIONS).camera_from_face
        delta = _project(holdout, pose.rotation, pose.translation_mm) - _project(holdout)
        rms.append(float(np.sqrt(np.mean(np.sum(delta ** 2, axis=1)))))
    assert rms[1] < 0.03 < rms[0]


def test_clipped_wings_support_center_without_using_flattened_core():
    center = (22.31, 19.67)
    seed = (22, 20)
    pixel = np.clip(np.rint(_spot(center, peak=360)), 0, 255).astype(np.uint8)
    assert refine_observed_marker(pixel, seed) is None
    assert refine_observed_marker(pixel, seed, allow_censored_core=True) == pytest.approx(center, abs=0.03)


@pytest.mark.parametrize("case", ["missing_side", "blur", "wide_plateau", "competing"])
def test_clipped_wings_require_independent_balanced_support(case):
    seed = (22, 20)
    a = _spot((22.31, 19.67), peak=360)
    if case == "missing_side":
        a[:, :22] = 17
    elif case == "blur":
        a = _spot(seed, sigma=(2.0, 0.85), peak=360)
    elif case == "wide_plateau":
        a[17:24, 19:26] = 255
    else:
        a += _spot((24, 21), sigma=(0.80, 1.0), peak=270) - 17
    pixel = np.clip(np.rint(a), 0, 255).astype(np.uint8)
    assert refine_observed_marker(pixel, seed, allow_censored_core=True) is None


@pytest.mark.parametrize("gain", [95, 175])
def test_unclipped_fit_cannot_ignore_an_occluded_inner_flank(gain):
    center = (22.31, 19.67)
    seed = (22, 20)
    pixel = np.rint(_spot(center, peak=gain)).astype(np.uint8)
    assert refine_observed_marker(pixel, seed) == pytest.approx(center, abs=0.03)
    # A missing flank is a contradiction, not evidence that may be dropped by
    # the brightness mask. The remaining samples still fit almost perfectly.
    pixel[19:22, 23] = 17
    assert refine_observed_marker(pixel, seed) is None


def test_broad_calibration_dot_localization_rejects_connected_clutter():
    from openflight.camera.subpixel_marker import refine_calibration_dot

    y, x = np.indices((41, 41), dtype=float)
    expected = (20.36, 20.62)
    radius = np.hypot(x - expected[0], y - expected[1])
    image = np.rint(20 + 200 / (1 + np.exp((radius - 4.2) / 0.42))).astype(np.uint8)
    detected = refine_calibration_dot(image, (21.4, 20.0))
    assert detected is not None
    assert np.linalg.norm(np.asarray(detected) - expected) < 0.15
    image[18:23, 24:34] = 220
    assert refine_calibration_dot(image, (21.4, 20.0)) is None


def test_saved_dot_centre_proposal_binds_to_exact_image():
    from hashlib import sha256
    from io import BytesIO

    import pytest

    from openflight.camera.real_shot_recorded_correspondence import (
        suggest_nearby_recorded_dot_centres,
    )

    yy, xx = np.indices((96, 96), dtype=float)
    centre = (30.26, 31.68)
    disk = np.hypot(xx - centre[0], yy - centre[1])
    y = np.rint(20 + 200 / (1 + np.exp((disk - 4.2) / .42))).astype(np.uint8)
    payload = y.tobytes() + bytes([128]) * (96 * 96 // 2)
    digest = sha256(payload).hexdigest()
    manifest = {
        "mode": {"width": 96, "height": 96, "format": 2, "pixel_format": "NV12", "numerator": 210, "denominator": 1},
        "frames": [{"index": 4, "offset": 0, "sha256": digest, "size": len(payload)}],
    }
    request = {"frame": {"index": 4, "frame_sha256": digest},
               "marker_pixels_px": {"A": [31.0, 31.0], "B": [70.0, 40.0]}}
    result = suggest_nearby_recorded_dot_centres(BytesIO(payload), manifest, request)
    assert result["evidence_class"] == "local_original_luma_requires_review"
    assert result["suggested_centres_px"] == {"A": pytest.approx(centre, abs=.15)}
    assert request["marker_pixels_px"]["A"] == [31.0, 31.0]
    with pytest.raises(ValueError, match="SHA-256"):
        suggest_nearby_recorded_dot_centres(BytesIO(b"h" + payload[1:]), manifest, request)
