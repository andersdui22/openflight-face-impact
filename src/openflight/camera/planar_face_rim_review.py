"""Cross-check observed occlusion against a calibrated club surface and ball."""

from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np

from .club_face_model import FaceSurface
from .partial_optical_rim_candidate import (
    PartialOpticalRimCandidate,
    _sample_partial_rim,
    _search_rays,
    _validated_inputs,
)
from .planar_face_occlusion_review import review_club_face_depth
from .real_shot_live_metric_profile import LiveMetricProfile

# Share the exact raster rays and optical criteria of the existing review.
# pylint: disable=protected-access


@dataclass(frozen=True)
class PlanarFaceRimReview:
    """Visible original pixels under a conditionally corroborated exclusion."""

    candidate: PartialOpticalRimCandidate
    reviewed_mask_pixel_count: int
    corroborated_mask_pixel_count: int
    physically_validated: Literal[False] = field(init=False, default=False)


def review_planar_face_partial_rim(  # pylint: disable=too-many-arguments,too-many-locals
    image, *, profile, camera_from_face, independent_ball_center_mm,
    center_xy_px, radius_px, independently_observed_mask, thresholds, clip_level,
    depth_margin_mm, outline_margin_mm,
):
    """Keep the original planar-only contract for existing callers."""
    return review_club_face_partial_rim(
        image, profile=profile, camera_from_face=camera_from_face,
        independent_ball_center_mm=independent_ball_center_mm,
        center_xy_px=center_xy_px, radius_px=radius_px,
        independently_observed_mask=independently_observed_mask, thresholds=thresholds,
        clip_level=clip_level, depth_margin_mm=depth_margin_mm, outline_margin_mm=outline_margin_mm,
        _planar_only=True,
    )


def review_club_face_partial_rim(  # pylint: disable=too-many-arguments,too-many-locals
    image, *, profile, camera_from_face, independent_ball_center_mm,
    center_xy_px, radius_px, independently_observed_mask, thresholds, clip_level,
    depth_margin_mm, outline_margin_mm, _planar_only=False,
):
    """Use only the intersection of manually supported pixels and near face rays.

    Use original full-size luma; a positive model result alone cannot mark any
    pixel as hidden. Provide separately qualified ball and face geometry in
    the same calibrated camera frame. The resulting rim is review-only.
    """
    raster, observed, center = _validated_inputs(
        image, independently_observed_mask, (center_xy_px, radius_px), thresholds, clip_level,
    )
    if (not isinstance(profile, LiveMetricProfile)
            or raster.shape[::-1] != profile.calibration.image_size):
        raise ValueError("original luminance dimensions must match calibrated optics")
    if _planar_only and profile.face.surface is not FaceSurface.PLANAR:
        raise ValueError("A measured planar face outline is required")
    rays = _search_rays(raster.shape, center, radius_px)
    xy = np.unique(np.concatenate(rays), axis=0)
    xy = xy[observed[xy[:, 1], xy[:, 0]]]
    if not xy.size:
        raise ValueError("observed mask does not intersect the search annulus")
    depth = review_club_face_depth(
        profile, camera_from_face, independent_ball_center_mm, xy,
        depth_margin_mm=depth_margin_mm, outline_margin_mm=outline_margin_mm,
    )
    near = xy[np.asarray(depth.ray_statuses) == "face_ahead_in_model"]
    if not near.size:
        raise ValueError("observed mask lacks independent near-face support at the rim")
    blocked = np.zeros_like(observed)
    blocked[near[:, 1], near[:, 0]] = True
    # Deliberately do not dilate: adjacent pixels have not passed both checks.
    candidate = _sample_partial_rim(
        raster, center, radius_px, rays, blocked, thresholds=thresholds, clip_level=clip_level,
        excluded_support=observed,
    )
    if any(observed[y, x] for x, y in candidate.samples_xy_px):
        raise ValueError("a proposed rim pixel conflicts with the independent occluder observation")
    if candidate.subpixel and any(
        observed[y, x] for edge in candidate.subpixel.edges for x, y in (edge.outside_xy_px,)
    ):
        candidate = replace(candidate, subpixel=None)
    return PlanarFaceRimReview(candidate, len(xy), len(near))
