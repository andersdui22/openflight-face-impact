"""Compare a measured planar face and separate sphere hypothesis along calibrated rays."""

from dataclasses import dataclass, field
from math import isfinite
from typing import Literal

import numpy as np

from .calibrated_rays import calibrated_pixel_rays
from .club_face_model import FaceSurface
from .real_shot_live_metric_profile import LiveMetricProfile, canonical_face_coordinates
from .real_shot_metric import _cross, _outline_vertices
from .rigid_frame import RigidFrameTransform

# pylint: disable=protected-access

RayStatus = Literal[
    "face_ahead_in_model", "ball_ahead_in_model", "depth_order_unresolved",
    "outside_face_outline", "outside_ball_sphere_model",
]


@dataclass(frozen=True)
class PlanarFaceDepthReview:
    """One result per input ray. No mask, observed occlusion, or ignored edge is produced."""

    face_revision: str
    ray_statuses: tuple[RayStatus, ...]
    face_ahead_count: int
    observed_occlusion: Literal[False] = field(init=False, default=False)
    physically_validated: Literal[False] = field(init=False, default=False)


def _ray_order(direction, sphere, plane, margins):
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
    distance = intercept / component
    face_point = inverse.apply((distance * direction)[None, :])[0, :2]
    distance_to_edges = _cross(edges, face_point - outline) / np.linalg.norm(edges, axis=1)
    depth_margin, outline_margin = margins
    if np.min(distance_to_edges) <= outline_margin:
        return "outside_face_outline"
    half_chord = discriminant**.5
    if distance + depth_margin < projection - half_chord:
        return "face_ahead_in_model"
    if distance - depth_margin > projection + half_chord:
        return "ball_ahead_in_model"
    return "depth_order_unresolved"


def review_planar_face_depth(  # pylint: disable=too-many-arguments
    profile, camera_from_face, independent_ball_center_mm, pixels_px, *,
    depth_margin_mm, outline_margin_mm,
):
    """Check only the supplied model order; do not infer missing optical edges.

    Requires a measured planar front face and a separately qualified optical
    sphere centre in the same camera frame. The caller supplies conservative
    depth and outline margins independently of fitted reprojection residuals.
    """
    if not isinstance(profile, LiveMetricProfile) or profile.face.surface is not FaceSurface.PLANAR:
        raise ValueError("A measured planar face outline is required")
    if not isinstance(camera_from_face, RigidFrameTransform):
        raise ValueError("A separately supported calibrated face pose is required")
    margins = depth_margin_mm, outline_margin_mm
    if any(not isinstance(value, (int, float)) or isinstance(value, bool)
           or not isfinite(value) or value <= 0 for value in margins):
        raise ValueError("Provide positive independent depth and outline margins")
    corners = canonical_face_coordinates(profile.outline_xy_mm, profile.face_handedness)
    outline = _outline_vertices(corners)
    if outline is None:
        raise ValueError("The measured planar outline must be strictly convex")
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
    statuses = tuple(_ray_order(ray, sphere, plane, margins) for ray in rays)
    return PlanarFaceDepthReview(profile.revision, statuses, statuses.count("face_ahead_in_model"))
