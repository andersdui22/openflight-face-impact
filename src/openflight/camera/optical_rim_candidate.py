"""Review-only proposals from visible closed luminance contours.

An apparent circular contour is not proof of a physical ball silhouette.
Never pass these proposals to the metric solver as observed rim evidence
without independent corroboration of ball identity and optical visibility.
"""

from dataclasses import dataclass

import cv2 as cv
import numpy as np

from .ball_contour_extraction import extract_single_bright_contour

# OpenCV members are supplied by the native extension.
# pylint: disable=no-member


@dataclass(frozen=True)
class OpticalRimCandidate:
    """Original contour samples and model-only diagnostics in raster coordinates."""

    samples_xy_px: np.ndarray
    fitted_center_xy_px: tuple[float, float]
    fitted_radius_px: float
    max_threshold_shift_px: float
    clipped_interior_fraction: float
    status: str = "candidate_requires_optical_review"


def _contour_fit(contour, radius_range):
    center, axes, angle = cv.fitEllipse(contour.astype(np.float32))
    semiaxes = np.asarray(axes) / 2
    radius = float(np.prod(semiaxes)**0.5)
    if not radius_range[0] <= radius <= radius_range[1]:
        raise ValueError("contour radius disagrees with the independent proposal range")
    if min(semiaxes) < .82 * max(semiaxes):
        raise ValueError("contour is too elongated for an optical rim proposal")
    cosine, sine = np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))
    rotation = np.array([[cosine, -sine], [sine, cosine]])
    ellipse_coordinates = ((contour - center) @ rotation) / semiaxes
    residual = np.abs(np.linalg.norm(ellipse_coordinates, axis=1) - 1) * radius
    if np.percentile(residual, 95) > max(1.0, .06 * radius):
        raise ValueError("contour has inconsistent boundary or likely occlusion")
    return np.asarray(center), radius


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _settings(image, roi, thresholds, radius_range, clip_level):
    if image.ndim != 2 or image.dtype != np.uint8:
        raise ValueError("optical rim review requires original uint8 luminance")
    x0, y0, x1, y1 = roi
    if not (all(_is_int(value) for value in roi) and 0 <= x0 < x1 <= image.shape[1]
            and 0 <= y0 < y1 <= image.shape[0] and min(x1 - x0, y1 - y0) >= 9):
        raise ValueError("ROI must be an in-image box with room for a closed contour")
    if (not _is_int(clip_level) or len(thresholds) != 3
            or not all(_is_int(value) for value in thresholds)
            or not 0 <= thresholds[0] < thresholds[1] < thresholds[2] < clip_level <= 255):
        raise ValueError("provide three ascending luminance levels below the explicit clip code")
    if (len(radius_range) != 2 or not np.isfinite(radius_range).all()
            or not 8 <= radius_range[0] <= radius_range[1]):
        raise ValueError("provide an independent radius interval with at least 8 pixels")
    return image[y0:y1, x0:x1], (x0, y0)


def _boundary_distance(contour, shape):
    seeds = np.ones(shape, dtype=np.uint8)
    seeds[contour[:, 1], contour[:, 0]] = 0
    return cv.distanceTransform(seeds, cv.DIST_L2, cv.DIST_MASK_PRECISE)


def _has_local_drift(contours, shape, limit):
    contours = tuple(edge.astype(np.intp) for edge in contours)
    middle = contours[1]
    others = [edge for edge in (contours[0], contours[2]) if not np.array_equal(edge, middle)]
    if not others:
        return False

    def sustained_difference(gap, edge):
        unsupported = gap[edge[:, 1], edge[:, 0]] > limit
        # The contour is cyclic. A single raster corner is not a drifting arc.
        return bool(np.any(unsupported & np.roll(unsupported, 1) & np.roll(unsupported, -1)))

    reference = _boundary_distance(middle, shape)
    return any(sustained_difference(reference, edge)
               or sustained_difference(_boundary_distance(edge, shape), middle)
               for edge in others)


def _excluded_optical_support(contours, interior, excluded):
    # Check every threshold's bright support and the immediately adjacent
    # dark-side witnesses. Do not mask the image itself: a mask edge must
    # never manufacture a replacement silhouette.
    support = interior.copy()
    for edge in (contours[0], contours[2]):
        cv.fillPoly(support, [edge.astype(np.int32)], 1)
    neighborhood = cv.dilate(support, np.ones((3, 3), dtype=np.uint8))
    return bool(np.any(neighborhood.astype(bool) & excluded))


def propose_optical_rim_candidate(image, *, roi, thresholds, radius_range_px, clip_level,  # pylint: disable=too-many-arguments
                                  exclusion_mask=None):
    """Propose a contour, or reject clipped, conflicting or unstable image evidence.

    The ROI and radius interval must be supplied independently of any bright
    component in this frame. Screening tolerances are conservative software
    heuristics, not ELP measurements. An optional boolean mask marks known
    image pixels occluded by another object or unsuitable for rim review.
    """
    raster = np.asarray(image)
    crop, origin = _settings(raster, roi, thresholds, radius_range_px, clip_level)
    contours = [
        extract_single_bright_contour(
            crop, threshold=level, min_area_px=.65 * np.pi * radius_range_px[0]**2,
            min_circularity=.78, border_margin_px=2,
        )
        for level in thresholds
    ]
    fits = [_contour_fit(contour, radius_range_px) for contour in contours]
    center, radius = fits[1]
    change = float(max(np.linalg.norm(point - center) + abs(size - radius) for point, size in fits))
    tolerance = max(1.5, .06 * radius)
    if change > tolerance:
        raise ValueError("contour moves across luminance levels; optical boundary is uncertain")
    if _has_local_drift(contours, crop.shape, tolerance):
        raise ValueError("local optical boundary moves across luminance levels")

    contour = contours[1]
    interior = np.zeros(crop.shape, np.uint8)
    cv.fillPoly(interior, [contour.astype(np.int32)], 1)
    inside = interior.astype(bool)
    clip_fraction = float(np.mean(crop[inside] >= clip_level))
    if clip_fraction >= .75:
        raise ValueError("contour encloses a clipped plateau; possible specular reflection")
    if exclusion_mask is not None:
        excluded = np.asarray(exclusion_mask)
        if excluded.shape != raster.shape or excluded.dtype != np.bool_:
            raise ValueError("known occlusion mask must match the original luminance raster")
        x0, y0, x1, y1 = roi
        if _excluded_optical_support(contours, interior, excluded[y0:y1, x0:x1]):
            raise ValueError("contour or its edge support intersects a known occlusion")

    indexes = np.linspace(0, len(contour), min(32, len(contour)), endpoint=False, dtype=int)
    samples = contour[indexes] + origin
    return OpticalRimCandidate(samples, tuple(center + origin), radius, change, clip_fraction)
