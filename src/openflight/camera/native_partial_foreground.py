"""Find an editable foreground hypothesis from distinct native address images."""

from dataclasses import dataclass, field
from math import ceil, isfinite
from typing import Literal

import cv2 as cv
import numpy as np

from .real_shot_live_optical import MIN_OPTICAL_RIM_RADIUS_PX

# pylint: disable=no-member


@dataclass(frozen=True)
class ForegroundSuggestion:
    """A raster-change candidate, not an observed occlusion mask."""

    xyxy: tuple[int, int, int, int]
    inside_changed_pixels: int
    outside_changed_pixels: int
    operator_confirmation_required: Literal[True] = field(init=False, default=True)
    physically_validated: Literal[False] = field(init=False, default=False)


def _search_window(target, originals, center, radius):
    image = np.asarray(target)
    center = np.asarray(center, dtype=float)
    if image.ndim != 2 or image.dtype != np.uint8:
        raise ValueError("Provide original native luminance")
    if (center.shape != (2,) or not np.isfinite(center).all()
            or not isfinite(radius) or radius < MIN_OPTICAL_RIM_RADIUS_PX):
        raise ValueError("Provide a previously qualified center and radius")
    if len(originals) != 3 or any(
        frame.shape != image.shape or frame.dtype != image.dtype for frame in originals
    ):
        raise ValueError("Provide three same-mode address originals")
    extent = ceil(1.75 * radius)
    x, y = map(round, center)
    x0, y0, x1, y1 = x - extent, y - extent, x + extent + 1, y + extent + 1
    if not (0 <= x0 < x1 <= image.shape[1] and 0 <= y0 < y1 <= image.shape[0]):
        raise ValueError("The foreground search window is clipped by the native raster")
    yy, xx = np.ogrid[y0:y1, x0:x1]
    distance = np.hypot(xx - center[0], yy - center[1])
    prior = np.stack([value[y0:y1, x0:x1] for value in originals])
    return image[y0:y1, x0:x1], prior, distance, (x0, y0)


def _changed_components(target, address):
    # Require consistent contrast against every prior, not just a noisy median.
    stable = np.ptp(address, axis=0) <= 8
    difference = target.astype(np.int16)[None, ...] - address
    changed = stable & ((difference.min(axis=0) >= 20) | (difference.max(axis=0) <= -20))
    return cv.connectedComponentsWithStats(changed.astype(np.uint8), connectivity=8)


def _qualified_component(labels, stats, distance, radius, origin):
    inside = (distance >= .45 * radius) & (distance <= .93 * radius)
    outside = distance >= 1.12 * radius
    min_pixels = max(6, ceil(.01 * radius**2))
    candidates = []
    for label, (x, y, width, height, area) in enumerate(stats[1:], 1):
        if x == 0 or y == 0 or x + width >= distance.shape[1] or y + height >= distance.shape[0]:
            continue
        if not 2 * min_pixels <= area <= 1.2 * radius**2 or area < .45 * width * height:
            continue
        component = labels == label
        interior = int(np.count_nonzero(component & inside))
        exterior = int(np.count_nonzero(component & outside))
        if min(interior, exterior) < min_pixels:
            continue
        x0, y0 = origin[0] + int(x), origin[1] + int(y)
        bounds = x0, y0, x0 + int(width), y0 + int(height)
        yy, xx = np.nonzero(component & inside)
        xy = np.column_stack((xx + origin[0], yy + origin[1]))
        candidates.append((ForegroundSuggestion(bounds, interior, exterior), xy))
    return candidates[0] if len(candidates) == 1 else None


def suggest_foreground_change(
    target, address_originals, center_xy_px, radius_px, *, qualify_inner_pixels=None,
):
    """Offer one compact changed component that bridges the predicted ball edge.

    The inputs are from a previously bound static reference. This comparison
    does not establish that the visible change is a club, or mark a hidden edge.
    """
    roi, prior, distance, origin = _search_window(
        target, address_originals, center_xy_px, radius_px,
    )
    _, labels, stats, _ = _changed_components(roi, prior)
    result = _qualified_component(labels, stats, distance, radius_px, origin)
    if result is None:
        return None
    proposal, pixels = result
    if qualify_inner_pixels is not None:
        # Even coverage of the interior support in deterministic row-major order.
        indices = np.linspace(0, len(pixels) - 1, min(256, len(pixels)), dtype=int)
        if not qualify_inner_pixels(pixels[indices]):
            return None
    return proposal
