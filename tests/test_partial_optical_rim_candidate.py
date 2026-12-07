"""Known synthetic source contours, with no tracking or metric promotion."""

import numpy as np
import pytest

from openflight.camera.partial_optical_rim_candidate import propose_partial_optical_rim_candidate

Y, X = np.indices((150, 170))
CENTER = (80, 70)
RADIUS = 25
DISTANCE = np.hypot(X - CENTER[0], Y - CENTER[1])
MASK = X > 96


def _scene(mask=MASK):
    image = np.where(DISTANCE <= RADIUS, 165, 28).astype(np.uint8)
    image[mask] = 220
    return image


def _propose(image, mask=MASK, center=CENTER, radius=RADIUS):
    return propose_partial_optical_rim_candidate(
        image,
        center_xy_px=center,
        radius_px=radius,
        known_occlusion_mask=mask,
        thresholds=(75, 110, 142),
        clip_level=250,
    )


def test_reuses_visible_source_edge_pixels_of_partially_hidden_synthetic_ball():
    image = _scene()
    original = image.copy()
    candidate = _propose(image)
    assert candidate.status == "partial_candidate_requires_optical_review"
    assert 220 < candidate.angular_span_deg < 290
    assert candidate.fitted_center_xy_px == pytest.approx(CENTER, abs=1)
    assert candidate.fitted_radius_px == pytest.approx(RADIUS, abs=1)
    assert len(set(candidate.samples_xy_px)) > 30
    for x, y in candidate.samples_xy_px:
        assert not MASK[y, x] and image[y, x] == 165
        assert np.any(image[y - 1 : y + 2, x - 1 : x + 2] == 28)
        assert RADIUS - 1.5 <= DISTANCE[y, x] <= RADIUS
    np.testing.assert_array_equal(image, original)


@pytest.mark.parametrize("mask", [None, np.zeros_like(MASK), MASK.astype(np.uint8)])
def test_requires_independently_known_occluder(mask):
    with pytest.raises(ValueError, match="known-occlusion mask"):
        _propose(_scene(), mask=mask)


def test_one_sided_arc_is_insufficient_even_if_remaining_samples_all_fit():
    mask = X >= CENTER[0]
    with pytest.raises(ValueError, match="distributed"):
        _propose(_scene(mask), mask=mask)


def test_source_crop_and_unrelated_occluder_are_rejected():
    with pytest.raises(ValueError, match="clipped by the image"):
        _propose(_scene(), center=(24, 70))
    with pytest.raises(ValueError, match="does not intersect"):
        mask = X > 140
        _propose(_scene(mask), mask=mask)


@pytest.mark.parametrize("strength", [116, 255])
def test_weak_or_saturated_edge_is_not_sampled(strength):
    image = _scene()
    image[(DISTANCE <= RADIUS) & ~MASK] = strength
    with pytest.raises(ValueError, match="not enough stable"):
        _propose(image)


def test_mixed_ring_has_competing_radial_edges_and_is_not_silently_selected():
    image = _scene()
    image[(DISTANCE > RADIUS) & (DISTANCE < RADIUS + 2)] = 28
    image[(DISTANCE >= RADIUS + 2) & (DISTANCE < RADIUS + 3.5) & ~MASK] = 165
    with pytest.raises(ValueError, match="competing"):
        _propose(image)


def test_mismatched_independent_center_and_scale_are_rejected():
    with pytest.raises(ValueError, match="disagree"):
        _propose(_scene(), radius=27.5)


def test_unexplained_large_gap_is_not_inferred_to_be_occlusion():
    image = _scene()
    image[(Y < 70) & ~MASK] = 28
    with pytest.raises(ValueError, match="not enough stable"):
        _propose(image)


def test_local_unexplained_gap_is_not_bridged_despite_adequate_total_support():
    image = _scene()
    angle = np.arctan2(Y - CENTER[1], X - CENTER[0])
    image[(angle > 1.10) & (angle < 1.55) & ~MASK] = 28
    with pytest.raises(ValueError, match="unexplained gap"):
        _propose(image)


def test_subpixel_comparison_uses_exact_visible_edge_brackets_and_reduces_radius_bias():
    center = (80.27, 69.68)
    true_radius = 25.3
    radial = np.hypot(X - center[0], Y - center[1])
    # A sampled 2 px roll-off with a known midpoint at the true optical edge.
    image = np.rint(28 + 164 * np.clip(.5 + (true_radius - radial) / 2, 0, 1)).astype(np.uint8)
    image[MASK] = 220
    candidate = _propose(image, center=center, radius=true_radius)

    refined = candidate.subpixel
    assert refined is not None
    assert abs(refined.fitted_radius_px - true_radius) < .20
    assert abs(refined.fitted_radius_px - true_radius) < abs(candidate.fitted_radius_px - true_radius)
    assert refined.angular_span_deg >= 210
    assert set(row.inside_xy_px for row in refined.edges).issubset(candidate.samples_xy_px)
    for row in refined.edges:
        x0, y0 = row.inside_xy_px
        x1, y1 = row.outside_xy_px
        assert not MASK[y0, x0] and not MASK[y1, x1]
        assert image[y0, x0] >= 110 > image[y1, x1]
        xy = np.array(row.interpolated_xy_px)
        steps = np.subtract(row.outside_xy_px, row.inside_xy_px)
        assert np.dot(xy - row.inside_xy_px, steps) >= 0
        assert np.dot(xy - row.outside_xy_px, steps) <= 0
        col, row_index = np.floor(xy).astype(int)
        fx, fy = xy - (col, row_index)
        top = (1 - fx) * image[row_index, col] + fx * image[row_index, col + 1]
        bottom = (1 - fx) * image[row_index + 1, col] + fx * image[row_index + 1, col + 1]
        assert (1 - fy) * top + fy * bottom == pytest.approx(110, abs=.02)


def test_refinement_does_not_make_an_unexplained_arc_or_clip_acceptable():
    image = _scene()
    angle = np.arctan2(Y - CENTER[1], X - CENTER[0])
    image[(angle > 1.10) & (angle < 1.55) & ~MASK] = 255
    with pytest.raises(ValueError, match="unexplained gap"):
        _propose(image)


def test_weak_local_crossing_withholds_only_the_interpolation():
    image = _scene()
    image[70, 55] = 113
    image[70, 54] = 108
    candidate = propose_partial_optical_rim_candidate(
        image, center_xy_px=CENTER, radius_px=25.3, known_occlusion_mask=MASK,
        thresholds=(100, 110, 112), clip_level=250,
    )
    assert (55, 70) in candidate.samples_xy_px
    assert candidate.subpixel is None


def test_diagonal_partial_edge_is_bisected_on_original_bilinear_luminance():
    from openflight.camera.partial_optical_rim_candidate import _interpolated_edges

    raster = np.full((6, 6), 20, np.uint8)
    raster[2, 2] = 220
    raster[2, 3] = 180
    raster[3, 2] = 200
    points = np.array([[2, 2], [3, 3]])
    blocked = np.zeros_like(raster, dtype=bool)
    edge, = _interpolated_edges(raster, (points,), level=120, clip=250, excluded=blocked)
    # On the diagonal this patch is 220 - 60f - 140f², not 220 - 200f.
    root = (-60 + np.sqrt(60**2 + 4 * 140 * 100)) / 280
    assert edge.interpolated_xy_px == pytest.approx((2 + root, 2 + root), abs=4e-5)
    assert edge.inside_xy_px == (2, 2) and edge.outside_xy_px == (3, 3)
    blocked[2, 3] = True
    assert _interpolated_edges(raster, (points,), level=120, clip=250, excluded=blocked) is None
    blocked[2, 3] = False
    raster[3, 2] = 255
    assert _interpolated_edges(raster, (points,), level=120, clip=250, excluded=blocked) is None
