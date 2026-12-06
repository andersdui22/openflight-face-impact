"""Compare measured face and independent sphere hypotheses along calibrated rays."""

from dataclasses import dataclass, field
from math import isfinite
from typing import Literal

import numpy as np
from scipy.optimize import brentq

from .calibrated_rays import calibrated_pixel_rays
from .club_face_model import FaceSurface
from .real_shot_live_metric_profile import LiveMetricProfile, canonical_face_coordinates
from .real_shot_metric import _cross, _outline_vertices, _radii, _sag
from .rigid_frame import RigidFrameTransform

# pylint: disable=protected-access

RayStatus = Literal[
    "face_ahead_in_model", "ball_ahead_in_model", "depth_order_unresolved",
    "outside_face_outline", "outside_ball_sphere_model",
]


@dataclass(frozen=True)
class FaceDepthReview:
    """One result per input ray. No mask, observed occlusion, or ignored edge is produced."""

    face_revision: str
    ray_statuses: tuple[RayStatus, ...]
    face_ahead_count: int
    observed_occlusion: Literal[False] = field(init=False, default=False)
    physically_validated: Literal[False] = field(init=False, default=False)


def _ray_order(direction, sphere, plane, margins, curvature):
    along, squared = sphere
    # The sphere occupies [along - sqrt(discriminant), along + sqrt(discriminant)].
    projection = float(direction @ along)
    discriminant = projection**2 - squared
    if projection <= 0 or discriminant <= 0:
        return "outside_ball_sphere_model"
    inverse, normal, intercept, outline, edges = plane
    component = float(direction @ normal)
    if component >= -1e-8:
        return "depth_order_unresolved"
    depth_margin, outline_margin = margins
    if curvature is None:
        distance = intercept / component
        face_point = inverse.apply((distance * direction)[None, :])[0, :2]
        distance_to_edges = _cross(edges, face_point - outline) / np.linalg.norm(edges, axis=1)
        if np.min(distance_to_edges) <= outline_margin:
            return "outside_face_outline"
    else:
        distance, status = _curved_distance(
            inverse, direction, (outline, edges), outline_margin, curvature,
        )
        if distance is None:
            return status
    return _relative_depth(distance, projection, discriminant**.5, depth_margin)


def _relative_depth(distance, projection, half_chord, depth_margin):
    if distance + depth_margin < projection - half_chord:
        return "face_ahead_in_model"
    if distance - depth_margin > projection + half_chord:
        return "ball_ahead_in_model"
    return "depth_order_unresolved"



def _inset_ray_interval(origin, direction, outline_edges, margin, slab):
    outline, edges = outline_edges
    low, high = slab
    offset = _cross(edges, origin - outline) - margin * np.linalg.norm(edges, axis=1)
    rate = _cross(edges, direction)
    for constant, slope in zip(offset, rate, strict=True):
        if abs(slope) < 1e-12:
            if constant <= 0:
                return None
        elif slope > 0:
            low = max(low, -constant / slope)
        else:
            high = min(high, -constant / slope)
    return (low, high) if low < high else None


def _curved_distance(inverse, direction, outline_edges, margin, curvature):
    radii, floor = curvature
    origin = inverse.translation_mm
    local = inverse.rotation @ direction
    slab = (-origin[2] / local[2], (floor - origin[2]) / local[2])
    interval = _inset_ray_interval(origin[:2], local[:2], outline_edges, margin, slab)
    if interval is None:
        return None, "outside_face_outline"
    low, high = interval

    def residual(distance):
        point = origin + distance * local
        height, slope, _ = _sag(point[:2], radii)
        return point[2] - height, local[2] - slope @ local[:2]

    near_value, _ = residual(low)
    far_value, far_derivative = residual(high)
    # The sag is concave, so the residual derivative can only increase.
    # Require the entire candidate interval to be front-facing and single-root.
    if (
        not all(map(isfinite, (near_value, far_value, far_derivative)))
        or far_derivative >= -1e-8 or near_value < -1e-8 or far_value > 1e-8
    ):
        return None, "depth_order_unresolved"
    if abs(near_value) <= 1e-8:
        distance = low
    elif abs(far_value) <= 1e-8:
        distance = high
    else:
        try:
            distance = brentq(lambda value: residual(value)[0], low, high, xtol=1e-8)
        except (ValueError, RuntimeError):
            return None, "depth_order_unresolved"
    outline, edges = outline_edges
    point = origin[:2] + distance * local[:2]
    if np.min(_cross(edges, point - outline) / np.linalg.norm(edges, axis=1)) <= margin + 1e-8:
        return None, "outside_face_outline"
    return distance, None


def review_planar_face_depth(  # pylint: disable=too-many-arguments
    profile, camera_from_face, independent_ball_center_mm, pixels_px, *,
    depth_margin_mm, outline_margin_mm,
):
    """Keep the original planar-only contract for existing callers."""
    if not isinstance(profile, LiveMetricProfile) or profile.face.surface is not FaceSurface.PLANAR:
        raise ValueError("A measured planar face outline is required")
    return review_club_face_depth(
        profile, camera_from_face, independent_ball_center_mm, pixels_px,
        depth_margin_mm=depth_margin_mm, outline_margin_mm=outline_margin_mm,
    )


def review_club_face_depth(  # pylint: disable=too-many-arguments,too-many-locals
    profile, camera_from_face, independent_ball_center_mm, pixels_px, *,
    depth_margin_mm, outline_margin_mm,
):
    """Check a measured outline and surface against separate sphere geometry."""
    if not isinstance(profile, LiveMetricProfile) or profile.face.surface not in (
        FaceSurface.PLANAR, FaceSurface.CURVED,
    ):
        raise ValueError("A measured planar or curved face outline is required")
    if not isinstance(camera_from_face, RigidFrameTransform):
        raise ValueError("A separately supported calibrated face pose is required")
    margins = depth_margin_mm, outline_margin_mm
    if any(not isinstance(value, (int, float)) or isinstance(value, bool)
           or not isfinite(value) or value <= 0 for value in margins):
        raise ValueError("Provide positive independent depth and outline margins")
    corners = canonical_face_coordinates(profile.outline_xy_mm, profile.face_handedness)
    outline = _outline_vertices(corners)
    if outline is None:
        raise ValueError("The measured face outline must be strictly convex")
    ball = np.asarray(independent_ball_center_mm, dtype=float)
    radius = profile.ball_radius_mm
    if ball.shape != (3,) or not np.isfinite(ball).all() or not 0 < radius < ball[2]:
        raise ValueError("Provide the independent optical sphere in front of the camera")
    normal = camera_from_face.rotation[:, 2]
    intercept = float(camera_from_face.translation_mm @ normal)
    if intercept >= 0:
        raise ValueError("The measured front face does not face the camera")
    if not 1 <= len(pixels_px) <= 4096:
        raise ValueError("Provide one to 4096 original pixel rays to compare")
    rays = calibrated_pixel_rays(
        profile.calibration, pixels_px, image_size=profile.calibration.image_size,
    )
    sphere = ball, float(ball @ ball - radius**2)
    edges = np.roll(outline, -1, axis=0) - outline
    plane = camera_from_face.inverse(), normal, intercept, outline, edges
    radii = _radii(profile.face, outline)
    curvature = None if radii is None else (radii, _sag(np.abs(outline).max(axis=0), radii)[0])
    statuses = tuple(_ray_order(ray, sphere, plane, margins, curvature) for ray in rays)
    return FaceDepthReview(profile.revision, statuses, statuses.count("face_ahead_in_model"))
