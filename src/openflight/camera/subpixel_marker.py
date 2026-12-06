"""Conservative subpixel candidate for a previously observed reflection."""

import numpy as np


def _fit_marker(patch):
    yy, xx = np.mgrid[-3:4, -3:4]
    ring = (np.abs(xx) == 3) | (np.abs(yy) == 3)
    background = np.median(patch[ring])
    signal = patch - background
    peak = signal.max()
    if peak < 30 or patch.max() >= 250 or np.max(signal[ring]) > 0.25 * peak:
        return None
    mask = signal >= max(6, 0.12 * peak)
    x, y = xx[mask], yy[mask]
    if len(x) < 10:
        return None
    design = np.column_stack((x*x, x*y, y*y, x, y, np.ones(len(x))))
    values = np.log(signal[mask])
    fit, _, rank, _ = np.linalg.lstsq(design, values, rcond=None)
    if rank != 6 or np.max(np.abs(design @ fit - values)) > 0.16:
        return None
    curvature = -np.array(((2 * fit[0], fit[1]), (fit[1], 2 * fit[2])))
    eigen = np.linalg.eigvalsh(curvature)
    if eigen[0] < 1 / 1.65**2 or eigen[1] > 1 / 0.70**2 or eigen[1] > 2.25 * eigen[0]:
        return None
    return np.linalg.solve(curvature, fit[3:5])


def refine_observed_marker(image, seed_xy):
    """Fit the same bright lobe, or abstain; never infer identity or fill a missing dot."""
    raster = np.asarray(image)
    seed = np.asarray(seed_xy, dtype=float)
    if raster.ndim != 2 or raster.dtype != np.uint8:
        return None
    if seed.shape != (2,) or not np.isfinite(seed).all():
        return None
    x, y = map(round, seed)
    if not (3 <= x < raster.shape[1] - 3 and 3 <= y < raster.shape[0] - 3):
        return None
    center = _fit_marker(raster[y-3:y+4, x-3:x+4].astype(float))
    if center is None:
        return None
    refined = center + (x, y)
    if np.linalg.norm(refined - seed) > 0.75:
        return None
    return tuple(map(float, refined))
