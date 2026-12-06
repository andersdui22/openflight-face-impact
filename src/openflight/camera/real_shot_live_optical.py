"""Automatic corroboration of an optical contour around an independently tracked ball."""

import numpy as np

from .optical_rim_candidate import propose_optical_rim_candidate

MIN_OPTICAL_RIM_RADIUS_PX = 10


def live_optical_rim(image, tracked_ball, stationary_radius_px):
    """Return original rim candidates; a tracker center is not itself rim evidence.

    The stationary lock gives size support independent of the current
    raster component. The current observed tracker supplies localization
    only. This conservative bright-foreground model abstains if no clean
    optical boundary can be recovered. It is not physical validation.
    """
    candidate, _, _ = _qualified_live_optical_rim(image, tracked_ball, stationary_radius_px)
    return candidate


def _qualified_live_optical_rim(image, tracked_ball, stationary_radius_px, exclusion_mask=None):
    """Reuse the same entrance gates and retain the actual middle luminance level."""
    raster, (x, y), radius, roi, thresholds, clip = _rim_search(
        image, tracked_ball, stationary_radius_px,
    )
    result = propose_optical_rim_candidate(
        raster,
        roi=roi,
        thresholds=thresholds,
        radius_range_px=(0.8 * radius, 1.2 * radius),
        clip_level=clip,
        exclusion_mask=exclusion_mask,
    )
    if (
        np.hypot(result.fitted_center_xy_px[0] - x, result.fitted_center_xy_px[1] - y)
        > radius * 0.2
    ):
        raise ValueError("Optical contour does not corroborate the observed ball track")
    return result, thresholds[1], clip



def _rim_search(image, tracked_ball, stationary_radius_px):
    """Validate original luma and derive the ordinary live contrast levels."""
    raster = np.asarray(image)
    if raster.ndim != 2 or raster.dtype != np.uint8 or not isinstance(tracked_ball, dict):
        raise ValueError("No compatible original luminance and observed ball track")
    x, y = (tracked_ball.get(axis) for axis in ("x", "y"))
    values = (x, y, stationary_radius_px)
    if any(type(value) not in (int, float) or not np.isfinite(value) for value in values):
        raise ValueError("No finite observed ball position and independent stationary size")
    radius = stationary_radius_px
    if not MIN_OPTICAL_RIM_RADIUS_PX <= radius <= min(raster.shape) / 4:
        raise ValueError("The stationary ball is too small or large for optical rim review")
    half = int(np.ceil(1.65 * radius)) + 2
    cx, cy = round(x), round(y)
    x0, y0, x1, y1 = cx - half, cy - half, cx + half + 1, cy + half + 1
    if not (0 <= x0 < x1 <= raster.shape[1] and 0 <= y0 < y1 <= raster.shape[0]):
        raise ValueError("The ball is too close to the image boundary")
    crop = raster[y0:y1, x0:x1]
    yy, xx = np.ogrid[y0:y1, x0:x1]
    distance2 = (xx - x) ** 2 + (yy - y) ** 2
    core = crop[distance2 <= (radius * 0.45) ** 2]
    outside = crop[(distance2 >= (radius * 1.33) ** 2) & (distance2 <= (radius * 1.62) ** 2)]
    inner = float(np.percentile(core, 20))
    outer = float(np.percentile(outside, 85))
    if inner - outer < 20:
        raise ValueError("Insufficient independent ball-to-background contrast")
    thresholds = tuple(round(outer + t * (inner - outer)) for t in (0.25, 0.5, 0.75))
    clip = 250
    if thresholds[-1] >= clip:
        raise ValueError("Brightness leaves no room to identify an unclipped boundary")
    return raster, (x, y), radius, (x0, y0, x1, y1), thresholds, clip
