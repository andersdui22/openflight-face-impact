"""Fixed raw pixels for local fit suggestions, not physical accuracy."""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.recorded_surface_landmark_matches import propose_surface_fit_landmark

_POINT = (70, 50)
_SHIFTED = (76, 46)
_FIT = "fit_views"


def _sample():
    rng = np.random.default_rng(726)
    source = np.full((100, 140), 42, dtype=np.uint8)
    source[40:61, 60:81] = rng.integers(30, 230, size=(21, 21), dtype=np.uint8)
    target = np.full_like(source, 64)
    target[36:57, 66:87] = source[40:61, 60:81] + 15
    return source, target


def test_distinct_patch_recovers_translated_pixel_despite_brightness_change():
    source, target = _sample()
    proposed = propose_surface_fit_landmark(source, target, _POINT, target_role=_FIT)
    assert proposed.pixel_xy == _SHIFTED
    assert proposed.correlation > .98
    assert proposed.reason is None


@pytest.mark.parametrize("role", ("validation_views", "other"))
def test_never_suggests_in_independent_or_unknown_roles(role):
    source, target = _sample()
    withheld = propose_surface_fit_landmark(source, target, _POINT, target_role=role)
    assert withheld.pixel_xy is None
    assert withheld.reason == "independent_view_no_proposals"


def test_repeated_pattern_and_one_dimensional_grooves_are_not_unique_evidence():
    source, target = _sample()
    target[43:58, 55:70] = source[43:58, 63:78]
    target[39:54, 69:84] = source[43:58, 63:78]
    # Two equal maxima separated across both orientations of the original texture.
    withheld = propose_surface_fit_landmark(source, target, _POINT, target_role=_FIT)
    assert withheld.pixel_xy is None
    assert withheld.reason == "ambiguous_patch_match"
    grooves = np.repeat((np.arange(140, dtype=np.uint8) % 4) * 55, 100).reshape(140, 100).T
    withheld = propose_surface_fit_landmark(grooves, grooves, _POINT, target_role=_FIT)
    assert withheld.reason == "insufficient_source_texture"


@pytest.mark.parametrize("case", ("blur", "occlusion", "dim", "boundary", "outside-search"))
def test_missing_or_degraded_texture_withholds_rather_than_guesses(case):
    source, target = _sample()
    point = _POINT
    if case == "blur":
        target = cv.GaussianBlur(target, (11, 11), 3)
    elif case == "occlusion":
        target[35:57, 69:85] = 220
    elif case == "dim":
        source[:] = 1
        source[48:52, 69:72] = 3
    elif case == "boundary":
        point = (5, 5)
    else:
        target[:] = 42
        target[36:57, 76:97] = source[40:61, 60:81]
    assert propose_surface_fit_landmark(source, target, point, target_role=_FIT).pixel_xy is None
