"""Conservative subpixel candidate for a previously observed reflection."""

import numpy as np

_LOG_PROFILE_RESIDUAL = 0.16


def _quadratic_location(design, values):
    fit, _, rank, _ = np.linalg.lstsq(design, values, rcond=None)
    if rank != 6 or np.max(np.abs(design @ fit - values)) > _LOG_PROFILE_RESIDUAL:
        return None
    curvature = -np.array(((2 * fit[0], fit[1]), (fit[1], 2 * fit[2])))
    eigen = np.linalg.eigvalsh(curvature)
    if eigen[0] < 1 / 1.65**2 or eigen[1] > 1 / 0.70**2 or eigen[1] > 2.25 * eigen[0]:
        return None
    return np.linalg.solve(curvature, fit[3:5]), fit


def _design(x, y):
    return np.column_stack((x*x, x*y, y*y, x, y, np.ones(len(x))))


def _clipped_location(signal, clipped, xx, yy):
    # A saturated sample gives a lower bound, not an intensity observation.
    support = (signal >= 25) & ~clipped
    x, y = xx[support], yy[support]
    if min(np.count_nonzero((x * sx > 0) & (y * sy > 0))
           for sx in (-1, 1) for sy in (-1, 1)) < 2:
        return None
    design, values = _design(x, y), np.log(signal[support])
    subset = (x + y) % 2 == 0
    fits = []
    for side in (subset, ~subset):
        fitted = (
            _quadratic_location(design[side], values[side])
            if np.count_nonzero(side) >= 7 else None
        )
        if fitted is None or (
            np.max(np.abs(design[~side] @ fitted[1] - values[~side])) > _LOG_PROFILE_RESIDUAL
        ):
            return None
        fits.append(fitted[0])
    if np.linalg.norm(fits[0] - fits[1]) > 0.15:
        return None
    fitted = _quadratic_location(design, values)
    if fitted is None:
        return None
    center, coefficients = fitted
    # Reject plateaus and asymmetric drops the retained wings cannot explain.
    saturated_fit = _design(xx[clipped], yy[clipped]) @ coefficients
    floor = np.log(0.90 * np.max(signal[clipped]))
    dark = (signal < 25) & ~clipped
    dark_fit = _design(xx[dark], yy[dark]) @ coefficients
    if np.any(saturated_fit < floor) or np.any(dark_fit > np.log(32)):
        return None
    return center


def _fit_marker(patch, allow_censored_core):
    half = patch.shape[0] // 2
    yy, xx = np.mgrid[-half:half+1, -half:half+1]
    ring = (np.abs(xx) == half) | (np.abs(yy) == half)
    signal = patch - np.median(patch[ring])
    peak = signal.max()
    if peak < 30 or np.max(signal[ring]) > 0.25 * peak:
        return None
    clipped = patch >= 250
    if clipped.any():
        return _clipped_location(signal, clipped, xx, yy) if allow_censored_core else None
    floor = max(6, 0.12 * peak)
    mask = signal >= floor
    if np.count_nonzero(mask) < 10:
        return None
    fitted = _quadratic_location(_design(xx[mask], yy[mask]), np.log(signal[mask]))
    if fitted is None:
        return None
    center, coefficients = fitted
    # A deep hole *inside* the measured lobe can be omitted by the fit's
    # brightness mask. Check those pixels without imposing a model on the
    # unconstrained tails. Adjacent support must flank the hole on an axis.
    flanked = np.zeros_like(mask)
    flanked[:, 1:-1] |= mask[:, :-2] & mask[:, 2:]
    flanked[1:-1, :] |= mask[:-2, :] & mask[2:, :]
    holes = flanked & ~mask
    predicted = _design(xx[holes], yy[holes]) @ coefficients
    if np.any(predicted > np.log(0.5 * peak)):
        return None
    return center


def refine_observed_marker(image, seed_xy, *, allow_censored_core=False):
    """Fit the same bright lobe, or abstain; never infer identity or fill a missing dot."""
    raster = np.asarray(image)
    seed = np.asarray(seed_xy, dtype=float)
    if (
        raster.ndim != 2 or raster.dtype != np.uint8
        or seed.shape != (2,) or not np.isfinite(seed).all()
    ):
        return None
    x, y = map(round, seed)
    half = 4 if allow_censored_core else 3
    if not (half <= x < raster.shape[1] - half and half <= y < raster.shape[0] - half):
        return None
    patch = raster[y-half:y+half+1, x-half:x+half+1]
    if allow_censored_core and not np.any(patch >= 250):
        return refine_observed_marker(raster, seed)
    center = _fit_marker(patch.astype(float), allow_censored_core)
    if center is None:
        return None
    refined = center + (x, y)
    if np.linalg.norm(refined - seed) > 0.75:
        return None
    return tuple(map(float, refined))


def _subpixel_crossings(patch, support, level):
    x_edges = support[:, :-1] != support[:, 1:]
    y_edges = support[:-1, :] != support[1:, :]
    yx, xx = np.nonzero(x_edges)
    yy, xy = np.nonzero(y_edges)
    x0, x1 = patch[yx, xx], patch[yx, xx + 1]
    y0, y1 = patch[yy, xy], patch[yy + 1, xy]
    if np.any((x0 >= level) == (x1 >= level)) or np.any((y0 >= level) == (y1 >= level)):
        return None
    return np.concatenate((
        np.column_stack((xx + (level - x0) / (x1 - x0), yx)),
        np.column_stack((xy, yy + (level - y0) / (y1 - y0))),
    )).astype(np.float32)


def _closed_dot_centre(cv, patch, level, half):
    _, labels = cv.connectedComponents((patch >= level).astype(np.uint8), connectivity=8)
    component = labels[half, half]
    if not component:
        return None
    support = labels == component
    if not 12 <= np.count_nonzero(support) <= 135:
        return None
    if any(row.any() for row in (support[0], support[-1], support[:, 0], support[:, -1])):
        return None
    edges = _subpixel_crossings(patch, support, level)
    if edges is None or len(edges) < 16:
        return None
    centre, axes, angle = cv.fitEllipse(edges)
    if min(axes) < 3 or max(axes) > 14 or max(axes) > min(axes) * 1.5:
        return None
    dx, dy = (edges - centre).T
    sine, cosine = np.sin(np.deg2rad(angle)), np.cos(np.deg2rad(angle))
    norm = np.hypot((cosine * dx + sine * dy) / axes[0], (-sine * dx + cosine * dy) / axes[1])
    if np.max(np.abs(norm * 2 - 1)) > 0.26:
        return None
    return np.asarray(centre)


def refine_calibration_dot(image, seed_xy):
    """Localize a user-identified visible, broad dot from multiple closed raw-luma edges."""
    import cv2 as cv  # pylint: disable=import-outside-toplevel,no-member

    raster, seed = np.asarray(image), np.asarray(seed_xy, dtype=float)
    if raster.ndim != 2 or raster.dtype != np.uint8 or seed.shape != (2,) or not np.isfinite(seed).all():
        return None
    x, y = map(round, seed)
    half = 8
    if not (half <= x < raster.shape[1] - half and half <= y < raster.shape[0] - half):
        return None
    patch = raster[y-half:y+half+1, x-half:x+half+1].astype(float)
    ring = np.concatenate((patch[0], patch[-1], patch[1:-1, 0], patch[1:-1, -1]))
    background = float(np.median(ring))
    peak = float(np.max(patch[half-2:half+3, half-2:half+3]))
    if peak - background < 35:
        return None
    centres = []
    for fraction in (0.45, 0.58, 0.71):
        centre = _closed_dot_centre(cv, patch, background + fraction * (peak - background), half)
        if centre is None:
            return None
        centres.append(centre)
    point = np.mean(centres, axis=0)
    if max(np.linalg.norm(centre - point) for centre in centres) > 0.32:
        return None
    point += (x - half, y - half)
    if np.linalg.norm(point - seed) > 2.5:
        return None
    return tuple(map(float, point))
