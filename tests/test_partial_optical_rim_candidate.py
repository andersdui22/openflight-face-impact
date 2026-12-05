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
