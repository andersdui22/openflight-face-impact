"""Controlled diagnostic observations. No acquired images or physical claims."""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.optical_rim_candidate import propose_optical_rim_candidate


def _scene():
    image = np.full((120, 180), 30, dtype=np.uint8)
    cv.circle(image, (105, 57), 19, 164, -1)
    return image


def _propose(image, **overrides):
    settings = {
        "roi": (62, 16, 151, 97), "thresholds": (70, 100, 132),
        "radius_range_px": (16., 22.), "clip_level": 230,
    }
    return propose_optical_rim_candidate(image, **{**settings, **overrides})


def test_full_candidate_samples_are_actual_raster_boundary_not_reconstructed_pixels():
    image = _scene()
    cv.circle(image, (101, 54), 6, 238, -1)  # localized interior specular glint
    original = image.copy()
    candidate = _propose(image)
    np.testing.assert_array_equal(image, original)
    assert candidate.status == "candidate_requires_optical_review"
    assert candidate.fitted_center_xy_px == pytest.approx((105., 57.), abs=.2)
    assert candidate.fitted_radius_px == pytest.approx(19., abs=1)
    assert 0 < candidate.clipped_interior_fraction < .2
    assert candidate.max_threshold_shift_px == 0
    samples = candidate.samples_xy_px
    assert len(samples) == 32
    assert np.all(samples == np.rint(samples))
    x, y = samples.astype(int).T
    assert np.all(image[y, x] == 164)
    assert not hasattr(candidate, "ball_pixel_evidence")


def test_known_occlusion_is_rejected_even_when_the_image_contour_looks_closed():
    image = _scene()
    occlusion = np.zeros(image.shape, dtype=bool)
    occlusion[58:64, 118:132] = True
    with pytest.raises(ValueError, match="known occlusion"):
        _propose(image, exclusion_mask=occlusion)


def test_clip_level_is_explicit_to_reject_bright_flat_specular_component():
    image = _scene()
    image[image > 70] = 235
    with pytest.raises(ValueError, match="clipped plateau"):
        _propose(image)


def test_unknown_partial_occlusion_is_not_promoted():
    image = _scene()
    cv.rectangle(image, (108, 36), (130, 77), 30, -1)
    with pytest.raises(ValueError, match="circularity|occlusion|elongated|radius"):
        _propose(image)


def test_small_highlight_does_not_replace_invisible_ball_edge():
    image = np.full((120, 180), 30, dtype=np.uint8)
    cv.circle(image, (105, 57), 12, 200, -1)
    with pytest.raises(ValueError, match="bright component|radius"):
        _propose(image)


def test_slightly_elliptical_apparent_silhouette_orientation():
    image = np.full((120, 180), 30, dtype=np.uint8)
    cv.ellipse(image, (105, 57), (20, 17), 35, 0, 360, 165, -1)
    observation = _propose(image)
    assert observation.fitted_center_xy_px == pytest.approx((105.0, 57.0), abs=.5)
    assert observation.fitted_radius_px == pytest.approx(np.sqrt(20*17), abs=1.)


def test_threshold_changes_detect_an_isolated_inner_patch_not_a_stable_silhouette():
    image = _scene()
    cv.circle(image, (102, 56), 17, 185, -1)
    with pytest.raises(ValueError, match="moves across luminance"):
        _propose(image, thresholds=(70, 151, 177))


def test_cropped_roi_does_not_generate_a_complete_rim():
    with pytest.raises(ValueError, match="border margin|circularity"):
        _propose(_scene(), roi=(62, 16, 120, 97))


def test_two_close_round_candidates_remain_ambiguous():
    image = np.full((120, 180), 30, dtype=np.uint8)
    cv.circle(image, (82, 57), 17, 164, -1)
    cv.circle(image, (126, 57), 18, 164, -1)
    with pytest.raises(ValueError, match="exactly one"):
        _propose(image)


def test_pixel_identical_round_distraction_cannot_be_qualified_by_shape():
    # A synthetic reflector with the same raster cannot be distinguished by this method.
    # The API deliberately returns only a candidate instead of claiming an observed rim.
    apparent_disk = _scene()
    assert _propose(apparent_disk).status == "candidate_requires_optical_review"


@pytest.mark.parametrize("outward", (True, False))
def test_local_threshold_drift_cannot_hide_in_agreeing_global_ellipses(outward):
    yy, xx = np.ogrid[:140, :170]
    dx, dy = xx - 81, yy - 67
    radius = np.hypot(dx, dy)
    sector = np.abs(np.arctan2(dy, dx) - .60) < .12
    image = np.where(radius <= 27, 164, 30).astype(np.uint8)
    settings = dict(roi=(29, 17, 133, 117), thresholds=(65, 100, 132), radius_range_px=(22., 32.))
    assert _propose(image, **settings).max_threshold_shift_px == 0.
    # A thin band in a short arc shares the bright component at lower levels.
    # Ellipse centre/radius drift is under 0.7 pixels, though the edge moves 4 pixels.
    band = (27 < radius) & (radius <= 31) if outward else (23 < radius) & (radius <= 27)
    image[sector & band] = 113
    with pytest.raises(ValueError, match="local optical boundary moves"):
        _propose(image, **settings)


def test_full_rim_abstains_when_occluder_supplies_the_dark_side_of_a_closed_edge():
    image = _scene()
    # Pixel 124 is the last bright point on the horizontal line and 125 is
    # already outside the fitted contour, but supplies its dark-side contrast.
    assert image[57, 124] == 164 and image[57, 125] == 30
    mask = np.zeros_like(image, dtype=bool)
    mask[57, 125] = True
    with pytest.raises(ValueError, match="known occlusion"):
        _propose(image, exclusion_mask=mask)


def test_separated_occluder_does_not_veto_unmasked_rim_evidence():
    image = _scene()
    mask = np.zeros_like(image, dtype=bool)
    mask[57, 126] = True
    clean = _propose(image)
    separated = _propose(image, exclusion_mask=mask)
    np.testing.assert_array_equal(clean.samples_xy_px, separated.samples_xy_px)
