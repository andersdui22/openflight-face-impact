"""Model-only planar scale from a measured target and calibrated image rays."""

import cv2 as cv
import numpy as np

from .calibrated_rays import calibrated_pixel_rays
from .checkerboard_calibration import CheckerboardCalibration

# OpenCV functions are supplied by the native extension.
# pylint: disable=no-member


def _pairs(values, minimum, maximum, name):
    try:
        pairs = np.asarray(values)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must contain XY pairs") from error
    if (pairs.ndim != 2 or pairs.shape[1] != 2 or not minimum <= len(pairs) <= maximum
            or pairs.dtype.kind not in "iuf" or not np.isfinite(pairs).all()):
        raise ValueError(f"{name} requires {minimum}–{maximum} finite XY pairs")
    pairs = pairs.astype(np.float64)
    if len(np.unique(pairs, axis=0)) != len(pairs):
        raise ValueError(f"{name} points must be distinct")
    return pairs


def _spread(points, minimum_span):
    singular = np.linalg.svd(points - points.mean(axis=0), compute_uv=False)
    if singular[0] < minimum_span or singular[1] < singular[0] * 0.05:
        raise ValueError("Measured reference is too small or degenerate")


def _normalize_pixels(calibration, pixels):
    unit = calibrated_pixel_rays(calibration, pixels, image_size=calibration.image_size)
    return unit[:, :2] / unit[:, 2, None]


def _project(matrix, points):
    homogeneous = np.column_stack((points, np.ones(len(points)))) @ matrix.T
    depth = homogeneous[:, 2]
    if (not np.isfinite(homogeneous).all() or np.any(depth * depth[0] <= 0)
            or np.min(np.abs(depth)) < np.max(np.abs(depth)) * 0.15):
        raise ValueError("Reference plane is too close to the projective horizon")
    return homogeneous[:, :2] / depth[:, None]


def _error(predicted, measured, label):
    distance = np.linalg.norm(predicted - measured, axis=1)
    rms = float(np.sqrt(np.mean(distance**2)))
    if not np.isfinite(distance).all() or rms > 0.75 or float(np.max(distance)) > 1.5:
        raise ValueError(f"{label} planar board residual is too high")
    return rms


def project_planar_marker_reference(  # pylint: disable=too-many-arguments
    calibration: CheckerboardCalibration, marker_pixels_px, *, fit_pixels_px, fit_board_mm,
    validation_pixels_px, validation_board_mm,
):
    """Estimate board-local XY-mm marker coordinates, assuming coplanarity.

    Use disjoint measured correspondences from the same view. The quality
    limits describe the board fit only; they do not prove club coplanarity,
    measure impact uncertainty, or establish a physical face centre.
    """
    if not isinstance(calibration, CheckerboardCalibration):
        raise ValueError("A calibrated camera model is required for planar scale")
    markers = _pairs(marker_pixels_px, 4, 5, "Marker pixels")
    fit_px = _pairs(fit_pixels_px, 6, 256, "Fit pixels")
    fit_mm = _pairs(fit_board_mm, 6, 256, "Measured fit points")
    validation_px = _pairs(validation_pixels_px, 3, 256, "Held-out pixels")
    validation_mm = _pairs(validation_board_mm, 3, 256, "Measured held-out points")
    if len(fit_px) != len(fit_mm) or len(validation_px) != len(validation_mm):
        raise ValueError("Each measured board point needs its corresponding pixel")
    for first, second in [(fit_px, validation_px), (fit_mm, validation_mm)]:
        distances = np.linalg.norm(first[:, None] - second, axis=2)
        if np.any(distances < 0.5):
            raise ValueError("Fit and held-out correspondences must be distinct")
    _spread(fit_px, 10)
    _spread(fit_mm, 5)
    _spread(validation_px, 4)
    _spread(validation_mm, 2)
    normalized = _normalize_pixels(calibration, np.vstack((fit_px, validation_px, markers)))
    fit_n = normalized[:len(fit_px)]
    marker_n = normalized[-len(markers):]
    try:
        hull = cv.convexHull(fit_n.astype(np.float32))
        if any(cv.pointPolygonTest(hull, tuple(point), False) < 0 for point in marker_n):
            raise ValueError("Marker pixels would extrapolate outside the measured board area")
        transform, _ = cv.findHomography(fit_n, fit_mm, method=0)
    except cv.error as error:
        raise ValueError("Could not solve the measured planar board projection") from error
    if transform is None:
        raise ValueError("Measured planar board projection is degenerate")
    projected = _project(transform, normalized)
    fit_rms = _error(projected[:len(fit_px)], fit_mm, "Fit")
    validation_rms = _error(projected[len(fit_px):-len(markers)], validation_mm, "Held-out")
    coordinates = projected[-len(markers):]
    distances = [
        {"markers": [i + 1, j + 1], "distance_mm": float(np.linalg.norm(coords - coordinates[j]))}
        for i, coords in enumerate(coordinates) for j in range(i + 1, len(coordinates))
    ]
    return {
        "marker_xy_mm": coordinates.tolist(),
        "fit_rms_mm": fit_rms, "validation_rms_mm": validation_rms,
        "marker_distances_mm": distances,
        "coordinate_system": "measured_board_plane_xy_mm",
        "evidence_class": "model_estimate_assumes_coplanarity",
        "physically_validated": False,
    }
