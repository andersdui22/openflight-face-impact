"""Cross-check stationary ball depth with two independently calibrated cameras."""

from dataclasses import dataclass, field
from math import acos, asin, degrees, isfinite
from re import fullmatch
from typing import Literal

import numpy as np

from .calibrated_rays import calibrated_pixel_rays
from .real_shot_pose_3d import estimate_bound_ball_position
from .static_camera_pair_review import StaticCameraOptics, StaticCameraPairReview, _binding

# Reuse the static board coordinate binding rather than inventing a second one.
# pylint: disable=protected-access


@dataclass(frozen=True)
class StationaryBallView:
    """Verified, separately qualified optical rim pixels from a static original."""

    camera: StaticCameraOptics
    original_sha256: str
    rim_pixels_px: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class StaticBallDepthLimits:
    """Explicit review tolerances, not instrument accuracy or sensor timing."""

    min_parallax_deg: float
    max_ray_separation_mm: float
    max_same_center_delta_mm: float
    max_rim_residual_rad: float


@dataclass(frozen=True)
class SharedCenterRimCheck:
    """Original-ray discrepancies for the same proposed stationary sphere."""

    max_residual_rad: tuple[float, float]
    limit_rad: float
    supported_by_both: bool


@dataclass(frozen=True)
class StaticBallDepthReview:
    """Three independently calculated center proposals in primary optical XYZ."""

    source_hashes: tuple[str, str]
    primary_ball_center_mm: tuple[float, float, float]
    secondary_ball_center_in_primary_mm: tuple[float, float, float]
    triangulated_center_in_primary_mm: tuple[float, float, float]
    parallax_deg: float
    ray_separation_mm: float
    max_center_delta_mm: float
    shared_center_rim: SharedCenterRimCheck
    exposure_sync_verified: Literal[False] = field(init=False, default=False)
    physically_validated: Literal[False] = field(init=False, default=False)
    eligible_for_live_impact: Literal[False] = field(init=False, default=False)


def _positive_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and isfinite(value) and value > 0)


def _fit_camera_ball(view, radius, limit):
    return estimate_bound_ball_position(
        view.camera.optics, view.rim_pixels_px, image_size=view.camera.optics.image_size,
        radius_mm=radius, max_residual_rad=limit,
    ).center_camera_mm


def _closest_rays(primary, secondary, relative, limits):
    origin = relative.translation_mm
    left = primary / np.linalg.norm(primary)
    right = relative.rotation @ (secondary / np.linalg.norm(secondary))
    direction_agreement = abs(float(np.dot(left, right)))
    angle = degrees(acos(min(1., direction_agreement)))
    if angle < limits.min_parallax_deg:
        raise ValueError("Camera rays do not supply independent static ball-depth parallax")
    distances, _, rank, _ = np.linalg.lstsq(
        np.column_stack((left, -right)), origin, rcond=None,
    )
    if rank != 2 or not np.isfinite(distances).all() or np.any(distances <= 0):
        raise ValueError("Triangulated static center must be in front of both cameras")
    first = left * distances[0]
    second = origin + right * distances[1]
    separation = float(np.linalg.norm(first - second))
    if separation > limits.max_ray_separation_mm:
        raise ValueError("The two stationary-ball rays do not intersect within the review limit")
    return (first + second) / 2., angle, separation


def _rim_discrepancy(view, center, radius):
    calibration = view.camera.optics
    rays = calibrated_pixel_rays(
        calibration, view.rim_pixels_px, image_size=calibration.image_size,
    )
    distance = np.linalg.norm(center)
    if not np.isfinite(distance) or center[2] <= radius:
        raise ValueError("The proposed shared ball must lie in front of both cameras")
    axis = center / distance
    observed_angles = np.arctan2(np.linalg.norm(np.cross(rays, axis), axis=1), rays @ axis)
    return float(np.max(np.abs(observed_angles - asin(radius / distance))))


def review_static_ball_depth(  # pylint: disable=too-many-arguments
    pair, primary, secondary, *, same_unmoved_ball_confirmed, radius_mm, limits,
):
    """Compare two prior optical ranges to geometric parallax, only at rest.

    Source qualification and confirmation of the same physically unmoved ball
    are caller responsibilities. A static camera board transform is never
    treated as proof of dynamic pairing, sample timing, or contact precision.
    """
    if same_unmoved_ball_confirmed is not True:
        raise ValueError("Confirm the same unmoved ball was recorded by both fixed cameras")
    if not isinstance(pair, StaticCameraPairReview) or len(pair.fit) < 3 or len(pair.held_out) < 2:
        raise ValueError("Use a static two-camera board review with independent checks")
    if (
        not all(isinstance(view, StationaryBallView)
                and isinstance(view.camera, StaticCameraOptics) for view in (primary, secondary))
        or _binding(primary.camera) != pair.primary_binding
        or _binding(secondary.camera) != pair.secondary_binding
    ):
        raise ValueError("Ball views must match the reviewed camera, mode and optics revisions")
    hashes = primary.original_sha256, secondary.original_sha256
    if any(not isinstance(item, str) or not fullmatch(r"[a-f0-9]{64}", item)
           for item in hashes) or hashes[0] == hashes[1]:
        raise ValueError("Use two distinct verified original ball images")
    reviewed_boards = {digest for row in (*pair.fit, *pair.held_out)
                       for digest in (row.primary_frame_sha256, row.secondary_frame_sha256)}
    if reviewed_boards.intersection(hashes):
        raise ValueError(
            "Use original ball images separate from the camera-pair board fit and check"
        )
    if (
        not isinstance(limits, StaticBallDepthLimits)
        or not all(_positive_number(value) for value in (
            radius_mm, limits.min_parallax_deg, limits.max_ray_separation_mm,
            limits.max_same_center_delta_mm, limits.max_rim_residual_rad,
        ))
        or limits.min_parallax_deg >= 90
    ):
        raise ValueError("Use a positive measured radius and explicit static review limits")
    a = _fit_camera_ball(primary, radius_mm, limits.max_rim_residual_rad)
    b = _fit_camera_ball(secondary, radius_mm, limits.max_rim_residual_rad)
    inverse = pair.secondary_from_primary.inverse()
    proposed, angle, separation = _closest_rays(a, b, inverse, limits)
    b_primary = inverse.apply(b[None, :])[0]
    disagreement = max(float(np.linalg.norm(delta)) for delta in (
        a - b_primary, a - proposed, b_primary - proposed,
    ))
    if disagreement > limits.max_same_center_delta_mm:
        raise ValueError("Parallax and independent optical ball ranges disagree")
    # A small ray gap and similar centre estimates do not show that the
    # midpoint is tangent to the originally observed rims in both images.
    second_proposal = pair.secondary_from_primary.apply(proposed[None, :])[0]
    residuals = (
        _rim_discrepancy(primary, proposed, radius_mm),
        _rim_discrepancy(secondary, second_proposal, radius_mm),
    )
    rim_check = SharedCenterRimCheck(
        residuals, limits.max_rim_residual_rad, max(residuals) <= limits.max_rim_residual_rad,
    )
    return StaticBallDepthReview(
        hashes, tuple(map(float, a)), tuple(map(float, b_primary)), tuple(map(float, proposed)),
        angle, separation, disagreement, rim_check,
    )
