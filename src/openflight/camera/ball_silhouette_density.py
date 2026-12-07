"""Review sensitivity to directional sampling of the same accepted native rim."""

from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from scipy.optimize import least_squares

from .ball_silhouette_range import (
    BallSilhouettePosition,
    _require_rim_coverage,
    _unit_edge_rays,
    estimate_ball_position,
)

# The reference and alternative must use identical accepted source rays.
# pylint: disable=protected-access


@dataclass(frozen=True)
class BallSamplingDensityComparison:
    """Conditional weighting comparison, not a sensor error bound or new observation."""

    baseline: BallSilhouettePosition
    balanced: BallSilhouettePosition
    center_delta_mm: float
    physically_validated: Literal[False] = field(init=False, default=False)


def _ray_angles(rays, axis):
    return np.arctan2(np.linalg.norm(np.cross(rays, axis), axis=1), rays @ axis)


def _azimuth_weights(rays, tangent):
    dot = rays @ tangent
    angle = np.arctan2(dot[:, 1], dot[:, 0])
    order = np.argsort(angle)
    sorted_angle = angle[order]
    gaps = np.diff(sorted_angle, append=sorted_angle[0] + 2 * np.pi)
    # A missing sector isn't an observation. Cap the two sides of that gap
    # rather than extrapolating across it with large weights on its endpoints.
    limit = 2 * np.median(gaps)
    if limit <= 0:
        raise ValueError("The original rim does not support a sampling-density comparison")
    bounded = np.minimum(gaps, limit)
    weights = (bounded + np.roll(bounded, 1)) * .5
    output = np.empty(len(rays))
    output[order] = np.sqrt(weights / np.mean(weights))
    return output


def _balanced_cone(rays, baseline):
    direction = baseline.center_camera_mm / baseline.range_mm
    seed = np.eye(3)[np.argmin(np.abs(direction))]
    parallel = seed - (seed @ direction) * direction
    parallel /= np.linalg.norm(parallel)
    tangent = np.column_stack((parallel, np.cross(direction, parallel)))
    weights = _azimuth_weights(rays, tangent)

    def geometry(parameters):
        vector = direction + tangent @ parameters[:2]
        return vector / np.linalg.norm(vector), baseline.angular_radius_rad + parameters[2]

    def error(parameters):
        axis, half = geometry(parameters)
        return weights * (_ray_angles(rays, axis) - half)

    # Keep the optional fit local to the already accepted cone. Failure of
    # convergence at this bound withholds only the comparison.
    half = .5 * baseline.angular_radius_rad
    result = least_squares(error, np.zeros(3), bounds=(-half, half), max_nfev=32)
    if not result.success or result.active_mask.any() or not np.isfinite(result.x).all():
        raise ValueError("The sampling-density comparison has no supported local cone")
    return geometry(result.x)


def compare_ball_sampling_density(
    edge_rays: np.ndarray, *, radius_mm: float, max_residual_rad: float,
) -> BallSamplingDensityComparison:
    """Compare equal-ray and bounded angular-density fits under the same evidence gates.

    Diagnostic only. The existing estimate must qualify first. The alternative
    must pass the same original, unweighted maximum residual and coverage
    gates, regardless of how its objective weights individual rays.
    """
    baseline = estimate_ball_position(
        edge_rays, radius_mm=radius_mm, max_residual_rad=max_residual_rad,
    )
    rays = _unit_edge_rays(edge_rays)
    axis, half = _balanced_cone(rays, baseline)
    forward = np.all(rays @ axis > 0) and axis[2] > 0
    if not forward or not max(max_residual_rad, 1e-8) < half < np.pi / 2:
        raise ValueError("The sampling-density comparison needs a resolved forward cone")
    residual = float(np.max(np.abs(_ray_angles(rays, axis) - half)))
    if residual > max_residual_rad:
        raise ValueError("The sampling-density comparison exceeds the original maximum residual")
    _require_rim_coverage(axis, rays)
    distance = radius_mm / np.sin(half)
    center = axis * distance
    if not np.isfinite(center).all() or center[2] <= radius_mm:
        raise ValueError("The sampling-density comparison needs a sphere in front of the camera")
    balanced = BallSilhouettePosition(center, float(distance), float(half), residual)
    return BallSamplingDensityComparison(
        baseline, balanced, float(np.linalg.norm(center - baseline.center_camera_mm)),
    )
