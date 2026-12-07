"""Static geometric depth checks with unequal optics, not camera timing tests."""

# ruff: noqa: F811

from dataclasses import replace
from math import asin

import cv2 as cv
import numpy as np
import pytest
from test_static_camera_pair_review import _review, scene as camera_pair_scene  # noqa: F401

from openflight.camera.static_two_camera_ball_review import (
    StaticBallDepthLimits,
    StationaryBallView,
    review_static_ball_depth,
)

BALL = np.array([14., -12., 620.])
RADIUS = 21.35
LIMITS = StaticBallDepthLimits(4., 1., 2., .0002)


def _render_rim(camera, center, digest, width=2 * np.pi):
    axis = center / np.linalg.norm(center)
    right = np.cross([0., 1., 0.], axis)
    right /= np.linalg.norm(right)
    down = np.cross(axis, right)
    angles = np.linspace(0., width, 64, endpoint=False)
    alpha = asin(RADIUS / np.linalg.norm(center))
    rays = np.cos(alpha) * axis + np.sin(alpha) * (
        np.cos(angles)[:, None] * right + np.sin(angles)[:, None] * down
    )
    optics = camera.optics
    pixels = cv.projectPoints(
        rays, np.zeros(3), np.zeros(3), optics.camera_matrix, optics.distortion,
    )[0].reshape(-1, 2)
    return StationaryBallView(camera, digest, tuple(map(tuple, pixels)))


def _inputs(board_fixture, secondary_offset=(0., 0., 0.), width=2 * np.pi):
    a, b, _, _, _, truth = board_fixture
    secondary_center = truth.apply((BALL + secondary_offset)[None, :])[0]
    return _review(board_fixture), _render_rim(a, BALL, "1" * 64), _render_rim(
        b, secondary_center, "2" * 64, width=width,
    )


def _solve(*inputs, **options):
    return review_static_ball_depth(
        *inputs, **({"same_unmoved_ball_confirmed": True, "radius_mm": RADIUS, "limits": LIMITS}
                    | options),
    )


def test_known_static_ball_matches_two_ranges_and_calibrated_parallax(camera_pair_scene):
    result = _solve(*_inputs(camera_pair_scene))
    np.testing.assert_allclose(result.primary_ball_center_mm, BALL, atol=1e-6)
    np.testing.assert_allclose(result.secondary_ball_center_in_primary_mm, BALL, atol=.7)
    np.testing.assert_allclose(result.triangulated_center_in_primary_mm, BALL, atol=1.)
    assert result.parallax_deg > 4.
    assert result.max_center_delta_mm < 1.
    assert result.source_hashes == ("1" * 64, "2" * 64)
    assert not result.physically_validated
    assert not result.exposure_sync_verified
    assert not result.eligible_for_live_impact


def test_rejects_moving_ball_even_when_each_rim_in_isolation_fits(camera_pair_scene):
    with pytest.raises(ValueError, match="disagree|do not intersect"):
        _solve(*_inputs(camera_pair_scene, secondary_offset=(8., 4., 17.)))


def test_diameter_error_does_not_get_absorbed_into_triangulation(camera_pair_scene):
    with pytest.raises(ValueError, match="ranges disagree"):
        _solve(*_inputs(camera_pair_scene), radius_mm=RADIUS * 1.05)


def test_withholds_for_insufficient_parallax_or_visible_arc(camera_pair_scene):
    with pytest.raises(ValueError, match="parallax"):
        _solve(*_inputs(camera_pair_scene), limits=replace(LIMITS, min_parallax_deg=45.))
    with pytest.raises(ValueError, match="half the rim"):
        _solve(*_inputs(camera_pair_scene, width=np.pi * .75))


def test_requires_independent_cameras_originals_and_confirmed_static_scene(camera_pair_scene):
    pair, a, b = _inputs(camera_pair_scene)
    with pytest.raises(ValueError, match="unmoved"):
        _solve(pair, a, b, same_unmoved_ball_confirmed=False)
    with pytest.raises(ValueError, match="camera, mode and optics"):
        _solve(pair, b, a)
    with pytest.raises(ValueError, match="distinct verified"):
        _solve(pair, a, replace(b, original_sha256=a.original_sha256))
    with pytest.raises(ValueError, match="independent checks"):
        _solve(replace(pair, held_out=()), a, b)
    with pytest.raises(ValueError, match="separate from"):
        _solve(pair, a, replace(b, original_sha256=pair.held_out[0].secondary_frame_sha256))


def test_common_center_support_is_distinct_from_center_and_ray_agreement(camera_pair_scene):
    agreeing = _solve(*_inputs(camera_pair_scene))
    conflicting = _solve(*_inputs(camera_pair_scene, secondary_offset=(0., .35, 0.)))
    assert conflicting.max_center_delta_mm < LIMITS.max_same_center_delta_mm
    assert conflicting.ray_separation_mm < LIMITS.max_ray_separation_mm
    assert agreeing.shared_center_rim.supported_by_both
    assert not conflicting.shared_center_rim.supported_by_both
    for result in (agreeing, conflicting):
        compatibility = result.shared_center_rim
        assert compatibility.limit_rad == LIMITS.max_rim_residual_rad
        assert all(np.isfinite(value) and value >= 0 for value in compatibility.max_residual_rad)
        assert not result.physically_validated and not result.eligible_for_live_impact
    assert min(conflicting.shared_center_rim.max_residual_rad) > LIMITS.max_rim_residual_rad
