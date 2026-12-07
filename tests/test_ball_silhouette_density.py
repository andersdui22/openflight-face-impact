"""Generated known spheres, no estimates from archive or user calibration."""

import numpy as np
import pytest
from test_ball_silhouette_range import RADIUS, tangent_rim

from openflight.camera.ball_silhouette_density import compare_ball_sampling_density


def _compare(rays, budget=.003):
    return compare_ball_sampling_density(rays, radius_mm=RADIUS, max_residual_rad=budget)


def test_comparison_recovers_exact_nonuniform_off_axis_cone_without_changing_original():
    truth = np.array([186., -57., 630.])
    rays = tangent_rim(truth, np.r_[np.linspace(0, 6, 40), np.linspace(.11, .36, 24)])
    result = _compare(rays)
    assert result.baseline.center_camera_mm == pytest.approx(truth, abs=1e-8)
    assert result.balanced.center_camera_mm == pytest.approx(truth, abs=1e-8)
    assert not result.physically_validated


def test_spatial_weighting_limits_clustered_bias_in_admitted_sphere():
    truth = np.array([175., -63., 810.])
    base = np.linspace(0, 2*np.pi, 40, endpoint=False)
    cluster = np.linspace(.10, .40, 35)
    rays = np.vstack([tangent_rim(truth, base), tangent_rim(truth, cluster, radius=RADIUS + .62)])
    result = _compare(rays)
    old = np.linalg.norm(result.baseline.center_camera_mm - truth)
    new = np.linalg.norm(result.balanced.center_camera_mm - truth)
    assert new < .70 * old
    assert result.balanced.max_residual_rad <= .003
    # Similar reprojection does not imply the same reconstructed depth.
    assert result.center_delta_mm > 1


def test_does_not_try_to_rescue_existing_rejection():
    rays = tangent_rim([0, 0, 500], np.linspace(0, .9*np.pi, 24))
    with pytest.raises(ValueError, match="more than half"):
        _compare(rays)
