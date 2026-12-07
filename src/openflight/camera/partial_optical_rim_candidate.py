"""Review-only visible rim samples under independently known occlusion."""

from dataclasses import dataclass
from functools import partial

import cv2 as cv
import numpy as np

from .real_shot_live_optical import MIN_OPTICAL_RIM_RADIUS_PX
from .subpixel_optical_rim import _bisect_descending, _interpolated_luminance

# OpenCV members are supplied by the native extension.
# pylint: disable=no-member

_MIN_EDGE_CODE_DROP = 6


@dataclass(frozen=True)
class InterpolatedRimEdge:
    """An estimate bracketed by two original pixel centers."""

    inside_xy_px: tuple[int, int]
    outside_xy_px: tuple[int, int]
    interpolated_xy_px: tuple[float, float]


@dataclass(frozen=True)
class PartialSubpixelRim:
    """Refinement of the accepted visible arc only, with no reconstructed pixels."""

    edges: tuple[InterpolatedRimEdge, ...]
    fitted_center_xy_px: tuple[float, float]
    fitted_radius_px: float
    angular_span_deg: float


@dataclass(frozen=True)
class PartialOpticalRimCandidate:
    """Original raster pixels, never a reconstructed rim or calibrated position."""

    samples_xy_px: tuple[tuple[int, int], ...]
    fitted_center_xy_px: tuple[float, float]
    fitted_radius_px: float
    angular_span_deg: float
    status: str = "partial_candidate_requires_optical_review"
    subpixel: PartialSubpixelRim | None = None


def _validated_inputs(image, mask, proposal, levels, clip):
    center, radius = proposal
    raster, occluded = np.asarray(image), np.asarray(mask)
    center = np.asarray(center, dtype=float)
    if raster.ndim != 2 or raster.dtype != np.uint8:
        raise ValueError("use original uint8 luminance")
    if occluded.dtype != np.bool_ or occluded.shape != raster.shape or not occluded.any():
        raise ValueError("provide a nonempty independent known-occlusion mask")
    if (
        center.shape != (2,)
        or not np.isfinite(center).all()
        or not np.isfinite(radius)
        or radius < MIN_OPTICAL_RIM_RADIUS_PX
    ):
        raise ValueError(
            f"provide independent center and radius of at least {MIN_OPTICAL_RIM_RADIUS_PX} pixels"
        )
    if len(levels) != 3 or any(
        not isinstance(value, int) or isinstance(value, bool) for value in (*levels, clip)
    ):
        raise ValueError("provide three integer luminance levels and a clip code")
    if not 0 <= levels[0] < levels[1] < levels[2] < clip <= 255:
        raise ValueError("provide three ascending levels below the clip code")
    return raster, occluded, center


def _stable_edge_index(values, points, levels, clip, *, excluded_support=None):
    """Locate the original bright-side index of exactly one stable falling edge."""
    transitions = [
        np.flatnonzero((values[:-1] >= level) & (values[1:] < level)) for level in levels
    ]
    if any(len(indices) > 1 for indices in transitions):
        raise ValueError("competing rim edges")
    if any(indices.size == 0 for indices in transitions):
        return None
    low, middle, high = (indices[0] for indices in transitions)
    if high < 1 or low + 2 >= len(values) or np.linalg.norm(points[low] - points[high]) > 1.5:
        return None
    if (
        np.any(values[high - 1 : high + 1] >= clip)
        or np.any(values[high - 1 : high + 1] < levels[2])
        or np.any(values[low + 1 : low + 3] >= levels[0])
    ):
        return None
    # Require the entire two-sided brightness witness, not just the two
    # centers that bracket the interpolated edge, to be outside foreground.
    if excluded_support is not None and np.any(excluded_support[high - 1:low + 3]):
        return None
    return middle


def _ray_sample(values, points, levels, clip):
    index = _stable_edge_index(values, points, levels, clip)
    return None if index is None else tuple(int(v) for v in points[index])


def _interpolated_edges(raster, brackets, *, level, clip, excluded):
    # pylint: disable=protected-access
    start, stop = np.moveaxis(np.asarray(brackets), 1, 0)
    inside = raster[start[:, 1], start[:, 0]].astype(float)
    outside = raster[stop[:, 1], stop[:, 0]].astype(float)
    if np.any(inside >= clip) or np.any(inside - outside < _MIN_EDGE_CODE_DROP):
        return None
    sample = partial(_interpolated_luminance, raster, clip=clip, mask=excluded)
    try:
        refined = _bisect_descending(start, stop, level, sample)
    except ValueError:
        # Keep the original lattice samples when the diagonal needs an
        # excluded off-ray source pixel and cannot be safely refined.
        return None
    return tuple(
        InterpolatedRimEdge(tuple(map(int, x0)), tuple(map(int, x1)), tuple(map(float, xy)))
        for x0, x1, xy in zip(start, stop, refined, strict=True)
    )

def _refined_arc(edges, center, radius):
    if edges is None:
        return None
    try:
        fitted, radius_fit, span = _review_fit(
            tuple(edge.interpolated_xy_px for edge in edges), center, radius,
        )
    except ValueError:
        return None
    return PartialSubpixelRim(tuple(edges), fitted, radius_fit, span)



def _review_fit(samples, center, radius):
    vectors = np.asarray(samples) - center
    design = np.column_stack((2 * vectors, np.ones(len(vectors))))
    fit, _, rank, _ = np.linalg.lstsq(design, (vectors**2).sum(axis=1), rcond=None)
    offset = fit[:2]
    squared = float(fit[2] + offset @ offset)
    if rank != 3 or squared <= 0:
        raise ValueError("visible edges do not constrain a circle")
    fitted_radius = squared**0.5
    tolerance = max(1.5, 0.06 * radius)
    residual = np.abs(np.linalg.norm(vectors - offset, axis=1) - fitted_radius)
    if (
        np.linalg.norm(offset) > tolerance
        or abs(fitted_radius - radius) > tolerance
        or residual.max() > tolerance
    ):
        raise ValueError(
            "visible edges disagree with the independent center, scale or circular shape"
        )
    angles = np.sort(np.arctan2(vectors[:, 1] - offset[1], vectors[:, 0] - offset[0]))
    gap = np.diff(np.r_[angles, angles[0] + 2 * np.pi]).max()
    span = 360 - float(np.rad2deg(gap))
    if span < 210:
        raise ValueError(
            "rim samples are not distributed over substantially more than half of the rim"
        )
    return tuple(float(v) for v in center + offset), fitted_radius, span


def propose_partial_optical_rim_candidate(  # pylint: disable=too-many-arguments
    image, *, center_xy_px, radius_px, known_occlusion_mask, thresholds, clip_level
):
    """Return original visible edge pixels or raise ValueError on insufficient evidence.

    The caller must independently locate ball center/size and positively identify
    the occlusion; darkness or a missing edge alone is not an occlusion mask.
    Thresholds and clipping codes are explicit, not tuned to a camera.
    """
    raster, mask, center = _validated_inputs(
        image, known_occlusion_mask, (center_xy_px, radius_px), thresholds, clip_level
    )
    # Keep one raster-pixel margin from known occluder edges.
    blocked = cv.dilate(mask.astype(np.uint8), np.ones((3, 3), dtype=np.uint8))
    rays = _search_rays(raster.shape, center, radius_px)
    return _sample_partial_rim(
        raster, center, radius_px, rays, blocked, thresholds=thresholds, clip_level=clip_level,
    )


def _search_rays(shape, center, radius):
    half_width = max(4.0, 0.14 * radius)
    outer = radius + half_width
    if np.any(center - outer < 1) or np.any(center + outer > np.asarray(shape[::-1]) - 2):
        raise ValueError("proposal is clipped by the image boundary")
    radii = np.arange(radius - half_width, outer + 0.25, 0.5)
    result = []
    for theta in np.arange(72) * (2 * np.pi / 72):
        coordinates = np.rint(center + radii[:, None] * (np.cos(theta), np.sin(theta))).astype(int)
        delta = np.diff(coordinates, axis=0)
        result.append(coordinates[np.r_[True, np.any(delta != 0, axis=1)]])
    return result


def _sample_partial_rim(  # pylint: disable=too-many-arguments
    raster, center, radius_px, rays, blocked, *, thresholds, clip_level, excluded_support=None,
):
    # No edge is manufactured by filling masked pixels or drawing an estimated circle.
    samples = {}
    original_exclusion = (
        blocked if excluded_support is None else np.logical_or(blocked, excluded_support)
    )
    open_rays = blocked_rays = support = 0
    missing = []
    for points in rays:
        xx, yy = points.T
        if np.any(blocked[yy, xx]):
            blocked_rays += 1
            missing.append(False)
            continue
        open_rays += 1
        values = raster[yy, xx]
        excluded_ray = None if excluded_support is None else excluded_support[yy, xx]
        index = _stable_edge_index(
            values, points, thresholds, clip_level, excluded_support=excluded_ray,
        )
        missing.append(index is None)
        if index is not None:
            support += 1
            point = tuple(map(int, points[index]))
            samples.setdefault(point, points[index:index + 2])
    if not blocked_rays:
        raise ValueError("known occlusion does not intersect the search annulus")
    if len(samples) < 20 or support < 0.80 * open_rays:
        raise ValueError("not enough stable visible rim evidence outside the known occlusion")
    wrapped_missing = missing + missing[:3]
    if any(all(wrapped_missing[idx : idx + 4]) for idx in range(len(missing))):
        raise ValueError("unexplained gap outside the known occlusion")
    observed = tuple(samples)
    fitted_center, fitted_radius, span = _review_fit(observed, center, radius_px)
    edges = _interpolated_edges(
        raster, tuple(samples.values()), level=thresholds[1], clip=clip_level,
        excluded=original_exclusion,
    )
    return PartialOpticalRimCandidate(
        observed, fitted_center, fitted_radius, span,
        subpixel=_refined_arc(edges, center, radius_px),
    )
