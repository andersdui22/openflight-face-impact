"""Experimental repeatable, native rim sampling within a stationary address window."""

from dataclasses import dataclass
from itertools import islice

import cv2 as cv
import numpy as np

from .optical_edge_support_review import _bounded_proposal
from .partial_optical_rim_candidate import _ray_sample, _review_fit
from .real_shot_live_optical import MIN_OPTICAL_RIM_RADIUS_PX

# pylint: disable=no-member,protected-access


@dataclass(frozen=True)
class StationaryRimReview:
    """Ray groups of (source position in window, original pixel), not a measured sphere."""

    support: tuple[tuple[tuple[int, tuple[int, int]], ...], ...]
    fitted_center_xy_px: tuple[float, float]
    fitted_radius_px: float
    angular_span_deg: float
    physically_validated: bool = False


def _prepared_masks(masks, count, shape):
    if masks is None:
        return (None,) * count
    masks = tuple(islice(iter(masks), count + 1))
    if len(masks) != count:
        raise ValueError("Provide a mask or None for each original frame")
    output = []
    for mask in masks:
        if mask is None:
            output.append(None)
        elif not isinstance(mask, np.ndarray) or mask.dtype != np.bool_ or mask.shape != shape:
            raise ValueError("Known occlusion must be a boolean raster matching the original")
        else:
            output.append(cv.dilate(mask.astype(np.uint8), np.ones((3, 3), dtype=np.uint8)))
    return tuple(output)


def _ray_points(center, radii, theta):
    grid = np.rint(center + radii[:, None] * (np.cos(theta), np.sin(theta))).astype(int)
    return grid[np.r_[True, np.any(np.diff(grid, axis=0) != 0, axis=1)]]


def _source_samples(frames, masks, points, thresholds, clip):
    xx, yy = points.T
    samples, raw_profiles = [], []
    unknown = False
    for index, (image, mask) in enumerate(zip(frames, masks, strict=True)):
        if mask is not None and mask[yy, xx].any():
            continue
        raw = image[yy, xx]
        point = _ray_sample(raw, points, thresholds, clip)
        if point is None:
            unknown = True
        else:
            samples.append((index, point))
            raw_profiles.append((index, raw.tobytes()))
    if len(samples) >= 2:
        located = np.asarray([point for _, point in samples], dtype=float)
        if np.max(np.linalg.norm(located[:, None] - located[None, :], axis=2)) > 1.5:
            raise ValueError("Conflicting native edges in the stationary window")
    if len(samples) < 2 or unknown:
        return (), unknown, ()
    return tuple(samples), unknown, tuple(raw_profiles)


def _require_distinct_rim_inputs(results, count):
    # Hashing the bounding box alone also counts unrelated corners and masked pixels.
    by_frame = [[] for _ in range(count)]
    for sector, (_, _, profiles) in enumerate(results):
        for index, raw in profiles:
            by_frame[index].append((sector, raw))
    nonempty = [tuple(profile) for profile in by_frame if profile]
    if len(set(nonempty)) != len(nonempty):
        raise ValueError("Frames with identical contributing rim pixels cannot corroborate the fit")


def _independent_fit(support, center, radius, count):
    points = tuple(dict.fromkeys(point for ray in support for _, point in ray))
    if len(points) < 20:
        raise ValueError("Not enough repeated original rim pixels")
    fit_center, fit_radius, span = _review_fit(points, center, radius)
    for index in range(count):
        held = tuple(dict.fromkeys(point for ray in support for i, point in ray if i == index))
        training_rays = [tuple(point for i, point in ray if i != index) for ray in support]
        others = tuple(dict.fromkeys(
            point for ray in training_rays if len(ray) >= 2 for point in ray
        ))
        if len(held) < 8 or len(others) < 20:
            raise ValueError("Each original must contribute separate edge evidence")
        fit, r_fit, _ = _review_fit(others, center, radius)
        residual = np.abs(np.linalg.norm(np.subtract(held, fit), axis=1) - r_fit)
        if residual.max() > max(1.5, 0.06 * radius):
            raise ValueError("An original frame disagrees with the fit from the other frames")
    return StationaryRimReview(support, fit_center, fit_radius, span)


def review_stationary_rim(  # pylint: disable=too-many-arguments
    images, *, center_xy_px, radius_px, thresholds, clip_level, independently_known_masks=None
):
    """Compare native edge pixels; the caller must establish stationary geometry.

    No alignment, interpolation, averaging or darkness-derived occlusion is allowed.
    This experiment is not used as a fallback for either moving departure endpoint.
    """
    frames = tuple(islice(iter(images), 9))
    if not 3 <= len(frames) <= 8:
        raise ValueError("Provide three to eight distinct stationary original frames")
    _bounded_proposal(frames, center_xy_px, radius_px, clip_level)
    if radius_px < MIN_OPTICAL_RIM_RADIUS_PX:
        raise ValueError("Radius below the existing minimum for optical rim review")
    if len(thresholds) != 3 or any(
        not isinstance(value, int) or isinstance(value, bool) for value in thresholds
    ):
        raise ValueError("Provide three integer edge levels and an integer clip code")
    if not 0 <= thresholds[0] < thresholds[1] < thresholds[2] < clip_level <= 255:
        raise ValueError("Provide three increasing edge levels below the clip code")
    center = np.asarray(center_xy_px, dtype=float)
    masks = _prepared_masks(independently_known_masks, len(frames), frames[0].shape)
    band = max(4.0, 0.14 * radius_px)
    radii = np.arange(radius_px - band, radius_px + band + 0.25, 0.5)
    results = [
        _source_samples(frames, masks, _ray_points(center, radii, angle), thresholds, clip_level)
        for angle in np.arange(72) * (2 * np.pi / 72)
    ]
    unknown = [item[1] for item in results]
    wrapped = unknown + unknown[:3]
    if sum(unknown) > 14 or any(all(wrapped[i:i+4]) for i in range(len(unknown))):
        raise ValueError("Unexplained rim gap in the stationary window")
    _require_distinct_rim_inputs(results, len(frames))
    support = tuple(samples for samples, _, _ in results if samples)
    return _independent_fit(support, center, radius_px, len(frames))
