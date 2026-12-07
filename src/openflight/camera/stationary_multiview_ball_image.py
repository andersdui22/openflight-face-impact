"""Static, full-raster optical ball centers from disjoint blocks of original luma."""

from dataclasses import dataclass
from hashlib import sha256

import cv2 as cv
import numpy as np
from scipy.optimize import least_squares


@dataclass(frozen=True)
class StationaryBallImageObservation:
    """Observed silhouette center, not a physical sphere center or radius."""

    silhouette_center_px: tuple[float, float]
    apparent_diameter_px: float
    center_repeatability_px: float
    minimum_supported_sectors: int
    original_luma_sha256: tuple[str, ...]


def _edge(raster, point, limits):
    inner, outer = limits
    radius = np.linspace(inner - 2, outer + 2, int((outer - inner + 4) * 4) + 1)
    theta = np.linspace(0, 2 * np.pi, 96, endpoint=False)
    directions = np.column_stack((np.cos(theta), np.sin(theta)))
    spots = point + directions[:, None] * radius[None, :, None]
    z = cv.remap(np.ascontiguousarray(raster, dtype=np.float32), spots[:, :, 0].astype(np.float32),
                 spots[:, :, 1].astype(np.float32), cv.INTER_CUBIC)
    slope = -np.gradient(z, radius, axis=1)
    xx = np.arange(len(theta))
    maxima = np.argmax(slope, axis=1)
    primary = slope[xx, maxima]
    other = np.max(np.where(np.abs(radius[None, :] - radius[maxima, None]) > 2.4, slope, -1), axis=1)
    valid = ((primary >= 6.) & (other < .91 * primary)
             & (maxima > 1) & (maxima < len(radius) - 2)
             & (z[:, 0] - z[:, -1] > 9.))
    if int(valid.sum()) < 36:
        raise ValueError("Too few independent radial edges or competing local reflections")
    ii = maxima[valid]
    ss = slope[xx[valid], ii]
    left = slope[xx[valid], ii - 1]
    right = slope[xx[valid], ii + 1]
    correction = np.divide(.5 * (left - right), left - 2 * ss + right,
                           out=np.zeros_like(ss), where=np.abs(left - 2 * ss + right) > 1e-5)
    radii = radius[ii] + np.clip(correction, -.75, .75) * (radius[1] - radius[0])
    pixels = point + directions[valid] * radii[:, None]

    def distance(parameters):
        return np.linalg.norm(pixels - parameters[:2], axis=1) - parameters[2]

    fit = least_squares(distance, np.r_[point, np.median(radii)], loss="cauchy", f_scale=.4)
    good = np.abs(distance(fit.x)) <= max(.75, .035 * fit.x[2])
    sectors = set(np.flatnonzero(valid)[good] // 8)
    if (not fit.success or len(sectors) < 8 or any(not sectors.intersection(range(q, q + 3))
                                                  for q in (0, 3, 6, 9))
            or not inner <= fit.x[2] <= outer or np.linalg.norm(fit.x[:2] - point) >= fit.x[2] / 4):
        raise ValueError("Partial rim cannot support a stable independent silhouette center")
    return fit.x, len(sectors)


def observe_stationary_ball_image(frames, *, search_center_xy_px, radius_range_px):
    """Median blocks reduce noise without rewriting raw images or using size for depth.

    The search anchor and size window localize a *candidate* only. The three
    chronological blocks must corroborate it; repeated input and motion abstain.
    Use separate installation limits and optical projection for any 3D result.
    """
    originals = tuple(np.asarray(y) for y in frames)
    if (not 9 <= len(originals) <= 48 or any(y.shape != originals[0].shape or y.ndim != 2 or y.dtype != np.uint8
                                            for y in originals)):
        raise ValueError("Use 9 to 48 chronological original 8-bit luminance frames of one camera mode")
    sums = tuple(sha256(y.tobytes()).hexdigest() for y in originals)
    if len(set(sums)) != len(sums):
        raise ValueError("Repeated luminance does not provide independent stationarity")
    xy = np.asarray(search_center_xy_px, dtype=float)
    limits = np.asarray(radius_range_px, dtype=float)
    if (xy.shape != (2,) or limits.shape != (2,) or not np.isfinite(np.r_[xy, limits]).all()
            or not 5 <= limits[0] < limits[1] <= 160):
        raise ValueError("Use native-pixel center and bounded apparent-radius search range")
    radius = limits[1] + 4
    if np.any(xy - radius < 0) or np.any(xy + radius >= originals[0].shape[::-1]):
        raise ValueError("Original ball search region crosses the native image boundary")
    x0, y0 = np.floor(xy - radius).astype(int)
    x1, y1 = np.ceil(xy + radius).astype(int)
    blocks = np.array_split(np.arange(len(originals)), 3)
    fits = []
    for block in blocks:
        stack = np.stack([originals[i][y0:y1, x0:x1] for i in block])
        local = xy - [x0, y0]
        fusion = _edge(np.median(stack, axis=0), local, limits)
        for original in (stack[0], stack[len(stack) // 2], stack[-1]):
            raw_fit, _ = _edge(original, local, limits)
            if np.linalg.norm(raw_fit[:2] - fusion[0][:2]) > 1.0:
                raise ValueError("An original frame contradicts the stationary block center")
        fits.append(fusion)
    points = np.array([a for a, _ in fits])
    estimate = np.median(points, axis=0)
    xy_spread = float(np.max(np.linalg.norm(points[:, :2] - estimate[:2], axis=1)))
    if xy_spread > .65 or float(np.ptp(points[:, 2])) > .85:
        raise ValueError("Separate original blocks do not corroborate a stationary center and rim")
    return StationaryBallImageObservation(tuple(estimate[:2] + [x0, y0]), 2 * float(estimate[2]),
                                          max(.15, xy_spread), min(n for _, n in fits), sums)
