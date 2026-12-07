"""Diagnostic-only synthetic source evidence with known radial intensity."""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.optical_edge_support_review import review_optical_edge_support

Y, X = np.indices((160, 180))
CENTER = (90, 80)
RADIUS = 30
DIST = np.hypot(X - CENTER[0], Y - CENTER[1])


def _disk(inside=160, outside=20, radius=RADIUS):
    return np.where(DIST <= radius, inside, outside).astype(np.uint8)


def _review(*images, center=CENTER, radius=RADIUS):
    return review_optical_edge_support(images, center_xy_px=center, radius_px=radius)


def test_sharp_disk_discloses_signed_support_and_stable_radius_without_rim_samples():
    image = _disk()
    second = image.copy()
    second[80, 120] += 1
    result = _review(image, second)
    assert result.frame_count == 2
    assert result.status == "diagnostic_only"
    assert result.angular_span_deg >= 330
    assert result.max_unknown_gap_deg == 0
    assert result.radius_band_px == pytest.approx((26.4, 33.6))
    assert result.edge_clipped_fraction == 0
    assert not hasattr(result, "samples_xy_px")
    for row in result.sectors:
        assert row.median_radius_px == pytest.approx(RADIUS, abs=1.5)
        assert row.signed_drop_y == pytest.approx(140)
        assert row.radius_range_px[1] - row.radius_range_px[0] <= 0.5
        assert row.observed_frames == 2 and row.state == "supported"
    assert np.array_equal(image, _disk())


def test_signed_outward_brightening_is_not_support():
    result = _review(_disk(inside=25, outside=155))
    assert result.angular_span_deg == 0
    assert all(row.signed_drop_y < 0 and row.state == "weak" for row in result.sectors)


def test_flat_native_luma_is_not_corroboration():
    result = _review(np.full(DIST.shape, 1, dtype=np.uint8))
    assert result.angular_span_deg == 0
    assert result.max_unknown_gap_deg == 360
    assert all(row.signed_drop_y == 0 for row in result.sectors)


def test_broad_blur_is_not_credited_as_sharp_radius_support():
    blurred = cv.GaussianBlur(_disk(), (0, 0), 3.5)
    result = _review(blurred)
    assert result.angular_span_deg == 0
    assert all(row.state == "blurred" for row in result.sectors)


def test_distinguishes_core_clipping_from_clipped_edge():
    highlight = _disk()
    highlight[DIST < 8] = 255
    bright_center = _review(highlight)
    assert bright_center.core_clipped_fraction > 0.1
    assert bright_center.edge_clipped_fraction == 0.0
    assert bright_center.angular_span_deg >= 330

    saturated = _review(_disk(inside=255))
    assert saturated.core_clipped_fraction == 1
    assert saturated.edge_clipped_fraction > 0.4
    assert saturated.angular_span_deg == 0
    assert all(row.state == "clipped" for row in saturated.sectors)


def test_crescent_gap_flags_unknown_and_angles_increase_toward_image_down():
    image = _disk(outside=1)
    theta = np.mod(np.rad2deg(np.arctan2(Y - CENTER[1], X - CENTER[0])), 360)
    # Down and right. Open angular wedge is not an inferred occlusion mask.
    image[(theta > 5) & (theta < 95)] = 1
    result = _review(image)
    assert result.sectors[3].angle_deg == 45
    assert result.sectors[3].state == "unknown_dark_gap"
    assert result.sectors[-3].angle_deg == 315
    assert result.sectors[-3].state == "supported"
    assert result.max_unknown_gap_deg >= 60
    assert 180 < result.angular_span_deg < 330
    assert not hasattr(result, "occlusion_mask")


def test_nested_competing_outward_edges_are_not_supported():
    image = _disk(radius=RADIUS - 3)
    image[(DIST >= RADIUS + 1) & (DIST <= RADIUS + 5)] = 160
    result = _review(image)
    assert result.angular_span_deg == 0
    assert sum(row.state == "competing" for row in result.sectors) >= 20


def test_radius_drift_across_stationary_frames_is_not_consistency():
    result = _review(_disk(radius=RADIUS - 2), _disk(radius=RADIUS + 2))
    assert result.angular_span_deg == 0
    assert all(row.state == "unstable" for row in result.sectors)


def test_identical_crops_are_rejected_even_when_background_outside_proposal_changes():
    image = _disk()
    otherwise_distinct = image.copy()
    otherwise_distinct[0, 0] = 999 % 256
    with pytest.raises(ValueError, match="identical native luminance crops"):
        _review(image, otherwise_distinct)


@pytest.mark.parametrize(
    "images, kwargs",
    [
        ([], {}),
        ([_disk()] * 9, {}),
        ([_disk().astype(float)], {}),
        ([_disk()[..., None]], {}),
        ([_disk(), _disk()[:-1]], {}),
        ([_disk()], {"center_xy_px": (5, 5)}),
        ([_disk()], {"center_xy_px": (float("nan"), 80)}),
        ([_disk()], {"radius_px": float("inf")}),
        ([_disk()], {"radius_px": 4}),
        ([_disk()], {"clip_level": 256}),
    ],
)
def test_invalid_or_unbounded_native_input_is_rejected(images, kwargs):
    options = {"center_xy_px": CENTER, "radius_px": RADIUS, **kwargs}
    with pytest.raises(ValueError):
        review_optical_edge_support(images, **options)


@pytest.mark.parametrize("xy", ((90, 80), (132, 122)))
def test_core_or_crop_corner_changes_do_not_corroborate_edge_bands(xy):
    image = _disk()
    second = image.copy()
    x, y = xy
    second[y, x] += 1
    with pytest.raises(ValueError, match="sampled edge bands"):
        _review(image, second)
