"""Development-only local interpolation from an already qualified full rim."""

from dataclasses import dataclass, field
from functools import partial
from typing import Literal

import numpy as np

from .real_shot_live_optical import _qualified_live_optical_rim

# pylint: disable=protected-access

_OFFSETS_PX = np.arange(-1., 1.51, .5)
_MIN_HALF_PIXEL_DROP = 6.
_MAX_UPWARD_CODE = 3.


@dataclass(frozen=True)
class SubpixelRimReview:
    """Raw contour pixels and interpolated positions are deliberately separate."""

    original_samples_xy_px: np.ndarray
    interpolated_samples_xy_px: np.ndarray
    midpoint_luma: int
    physically_validated: Literal[False] = field(init=False, default=False)


def _ray_centers(points, center):
    delta = points - center
    lengths = np.linalg.norm(delta, axis=1)
    if len(points) < 24 or min(lengths) <= 0:
        raise ValueError("Subpixel review needs a sampled closed rim")
    angles = np.sort(np.arctan2(delta[:, 1], delta[:, 0]))
    if np.max(np.diff(np.r_[angles, angles[0] + 2 * np.pi])) > np.pi / 6:
        raise ValueError("Subpixel review cannot bridge an angular gap")
    return points[:, None, :] + (delta / lengths[:, None])[:, None, :] * _OFFSETS_PX[None, :, None]


def _interpolated_luminance(image, positions, clip, mask):
    x, y = np.moveaxis(positions, -1, 0)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    if (x0.min() < 0 or y0.min() < 0 or x0.max() + 1 >= image.shape[1]
            or y0.max() + 1 >= image.shape[0]):
        raise ValueError("Subpixel neighborhood is outside the original image")
    a, b = x - x0, y - y0
    weights = ((1 - a) * (1 - b), a * (1 - b), (1 - a) * b, a * b)
    indices = ((y0, x0), (y0, x0 + 1), (y0 + 1, x0), (y0 + 1, x0 + 1))
    value = np.zeros_like(x)
    for weight, key in zip(weights, indices, strict=True):
        patch = image[key]
        contributes = weight > 0
        if ((patch >= clip) & contributes).any():
            raise ValueError("Subpixel neighborhood contains clipped original pixels")
        if mask is not None and (mask[key] & contributes).any():
            raise ValueError("Subpixel neighborhood crosses a known exclusion")
        value += weight * patch
    return value


def _find_crossings(values, positions, middle, *, sample=None):
    descending = (values[:, :-1] > middle) & (values[:, 1:] <= middle)
    if (np.any(descending.sum(axis=1) != 1)
            or np.any(np.diff(values, axis=1) > _MAX_UPWARD_CODE)):
        raise ValueError("Subpixel rim needs one stable outward crossing at every original sample")
    rows = np.arange(len(values))
    indexes = np.argmax(descending, axis=1)
    inner, outer = values[rows, indexes], values[rows, indexes + 1]
    drop = inner - outer
    if np.any(drop < _MIN_HALF_PIXEL_DROP):
        raise ValueError("Subpixel rim has insufficient local edge contrast")
    fraction = (inner - middle) / drop
    start, stop = positions[rows, indexes], positions[rows, indexes + 1]
    if sample is None:
        return start + fraction[:, None] * (stop - start)
    return _bisect_descending(start, stop, middle, sample)


def _bisect_descending(start, stop, level, sample):
    # Along a diagonal the bilinear surface is not generally linear.
    # Bisect only the already-qualified half-pixel bracket; each midpoint
    # retains the original clipping and foreground checks.
    for _ in range(14):
        midpoint = (start + stop) * .5
        inside = (sample(midpoint) > level)[:, None]
        start, stop = np.where(inside, midpoint, start), np.where(inside, stop, midpoint)
    return (start + stop) * .5


def review_subpixel_optical_rim(
    image, tracked_ball, stationary_radius_px, *, exclusion_mask=None,
) -> SubpixelRimReview:
    """Estimate the middle-level edge between nearby raw pixels, not a lost arc.

    This comparison does not infer a 3D sphere, identity, exposure, or sensor
    accuracy. It cannot provide evidence where the existing rim was rejected.
    """
    candidate, middle, clip = _qualified_live_optical_rim(
        image, tracked_ball, stationary_radius_px, exclusion_mask,
    )
    original = candidate.samples_xy_px.copy()
    positions = _ray_centers(original, candidate.fitted_center_xy_px)
    mask = None if exclusion_mask is None else np.asarray(exclusion_mask)
    sample = partial(_interpolated_luminance, np.asarray(image), clip=clip, mask=mask)
    refined = _find_crossings(sample(positions), positions, middle, sample=sample)
    original.setflags(write=False)
    refined.setflags(write=False)
    return SubpixelRimReview(original, refined, middle)
