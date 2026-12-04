"""Experimental bright fiducial extraction for controlled offline face images.

This detects isolated bright markers, not a clubface or physical impact.
Detected image points are deliberately UNLABELLED; correspondence with known
clubface landmarks must be established separately before any pose estimation.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2 as cv
import numpy as np


@dataclass(frozen=True)
class MarkerShape:
    """Image-plane properties for one unlabelled candidate."""

    area_px2: float
    bounds_px: tuple[int, int, int, int]
    circularity: float
    elongation: float | None
    peak_luma: int
    binary_centroid_px: tuple[float, float]
    weighted_centroid_px: tuple[float, float]
    local_contrast: float


@dataclass(frozen=True)
class UnlabelledFaceMarkers:
    """Observed marker centres in pixel coordinates, without face identities."""

    centres_px: np.ndarray
    image_shape: tuple[int, int]
    shapes: tuple[MarkerShape, ...] = ()

    def __post_init__(self):
        centres = np.asarray(self.centres_px, dtype=np.float64)
        if centres.ndim != 2 or centres.shape[1] != 2 or not np.all(np.isfinite(centres)):
            raise ValueError("marker centres must be finite Nx2")
        centres = np.array(centres, copy=True)
        centres.setflags(write=False)
        object.__setattr__(self, "centres_px", centres)


def extract_unlabelled_bright_markers(
    image: np.ndarray, *, threshold: int = 220,
    min_area_px: float = 5.0, max_area_px: float = 400.0,
    min_circularity: float = 0.6, expected_count: int | None = 4, include_shapes: bool = False,
) -> UnlabelledFaceMarkers:
    """Reject ambiguous blobs instead of guessing their face identities.

    For controlled, synthetic or fiducial-marked images only. Not suitable
    for arbitrary unmarked clubheads, reflective balls or real-time capture.
    """
    if not isinstance(image, np.ndarray) or image.ndim != 2 or image.dtype != np.uint8:
        raise ValueError("marker image must be grayscale uint8")
    if not image.size or min(image.shape) < 8:
        raise ValueError("marker image is too small")
    if (not isinstance(threshold, int) or isinstance(threshold, bool)
            or not 0 <= threshold <= 255):
        raise ValueError("threshold must be uint8")
    if not (np.isfinite(min_area_px) and np.isfinite(max_area_px)
            and 0 < min_area_px <= max_area_px):
        raise ValueError("marker area bounds invalid")
    if not np.isfinite(min_circularity) or not 0 < min_circularity <= 1:
        raise ValueError("marker circularity threshold invalid")
    if expected_count is not None and (type(expected_count) is not int or not 3 <= expected_count <= 32):
        raise ValueError("expected marker count must be 3..32")
    _, binary = cv.threshold(image, threshold, 255, cv.THRESH_BINARY)
    contours, _ = cv.findContours(binary, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    candidates = []
    height, width = image.shape
    for contour in contours:
        area = cv.contourArea(contour)
        if not min_area_px <= area <= max_area_px:
            continue
        perimeter = cv.arcLength(contour, True)
        circularity = 4 * np.pi * area / perimeter**2 if perimeter > 0 else 0
        if circularity < min_circularity:
            continue
        x, y, w, h = cv.boundingRect(contour)
        if x <= 0 or y <= 0 or x + w >= width or y + h >= height:
            continue
        moments = cv.moments(contour)
        if moments["m00"] <= 0:
            continue
        centre = (moments["m10"] / moments["m00"], moments["m01"] / moments["m00"])
        shape = None
        if include_shapes:
            trace = moments["mu20"] + moments["mu02"]
            spread = np.hypot(moments["mu20"] - moments["mu02"], 2 * moments["mu11"])
            elongation = float(np.sqrt((trace + spread) / (trace - spread))) if trace > spread else None
            roi = image[y:y + h, x:x + w]
            mask = np.zeros(roi.shape, dtype=np.uint8)
            cv.drawContours(mask, [contour - np.array([x, y], dtype=contour.dtype)], -1, 255, cv.FILLED)
            peak = int(cv.minMaxLoc(roi, mask=mask)[1])
            support = (mask != 0) & (roi > threshold)
            rows, columns = np.nonzero(support)
            weights = roi[support].astype(float) - threshold
            binary_centre = (float(x + columns.mean()), float(y + rows.mean()))
            weighted_centre = (float(x + np.average(columns, weights=weights)),
                               float(y + np.average(rows, weights=weights)))
            surroundings = image[y - 1:y + h + 1, x - 1:x + w + 1]
            rim = np.ones(surroundings.shape, dtype=bool)
            rim[1:-1, 1:-1] = ~support
            contrast = float(peak - np.median(surroundings[rim]))
            shape = MarkerShape(area, (x, y, w, h), float(circularity), elongation, peak,
                                binary_centre, weighted_centre, contrast)
        candidates.append((centre, shape))
    if len(candidates) > 32 or (expected_count is not None and len(candidates) != expected_count):
        raise ValueError("marker observation ambiguous: unexpected blob count")
    candidates.sort(key=lambda candidate: (candidate[0][1], candidate[0][0]))
    points = np.asarray([centre for centre, _ in candidates], dtype=np.float64).reshape(-1, 2)
    return UnlabelledFaceMarkers(points, image.shape, tuple(shape for _, shape in candidates if shape is not None))



def associate_markers_with_reference(
    observation: UnlabelledFaceMarkers,
    reference_pixels_px: np.ndarray,
    *,
    max_distance_px: float,
    min_assignment_margin_px: float = 2.0,
) -> np.ndarray:
    """Associate observed centres with trusted reference pixels, fail closed.

    Reference coordinates must come from a separately established, labelled
    calibration/previous observation, not a guessed spatial ordering. No
    unmarked clubface recognition or physical validation is implied.
    """
    from itertools import permutations

    if not isinstance(observation, UnlabelledFaceMarkers):
        raise ValueError("marker association requires typed observation")
    reference = np.asarray(reference_pixels_px)
    observed = observation.centres_px
    if (reference.ndim != 2 or reference.shape != observed.shape
            or reference.dtype.kind not in "iuf"
            or not np.all(np.isfinite(reference))):
        raise ValueError("reference pixels must be finite and match observed markers")
    if (not np.isfinite(max_distance_px) or max_distance_px <= 0
            or not np.isfinite(min_assignment_margin_px)
            or min_assignment_margin_px < 0):
        raise ValueError("marker association tolerances invalid")
    if len(observed) > 8:
        raise ValueError("exhaustive marker association limited to eight points")
    if len(observed) < 3:
        raise ValueError("marker association needs at least three points")
    costs = np.linalg.norm(reference[:, None, :] - observed[None, :, :], axis=2)
    ranked = []
    for assignment in permutations(range(len(observed))):
        distances = costs[np.arange(len(observed)), assignment]
        ranked.append((float(np.sum(distances ** 2)), assignment, float(np.max(distances))))
    ranked.sort(key=lambda entry: entry[0])
    best, runner_up = ranked[0], ranked[1]
    if best[2] > max_distance_px:
        raise ValueError("marker association exceeds reference distance budget")
    if runner_up[0] - best[0] <= min_assignment_margin_px ** 2:
        raise ValueError("marker association ambiguous")
    matched = np.array(observed[list(best[1])], dtype=np.float64, copy=True)
    matched.setflags(write=False)
    return matched


def extract_offline_marker_components(image, *, threshold, min_area_px, max_area_px):
    """Observe distinct compact reflections using actual bright pixel counts."""
    binary = (image >= max(1, threshold)).astype(np.uint8)
    count, labels, stats, centroids = cv.connectedComponentsWithStats(binary, connectivity=8)
    shapes = []
    height, width = image.shape
    for label in range(1, count):
        x, y, w, h, area = map(int, stats[label])
        if not min_area_px <= area <= max_area_px or min(w, h) < 2:
            continue
        if x == 0 or y == 0 or x + w >= width or y + h >= height:
            continue
        if area < 0.4 * w * h or max(w, h) > 4 * min(w, h):
            continue
        support = labels[y:y + h, x:x + w] == label
        roi = image[y:y + h, x:x + w]
        rows, columns = np.nonzero(support)
        weights = roi[support].astype(float) - threshold + 1
        weighted = (float(x + np.average(columns, weights=weights)),
                    float(y + np.average(rows, weights=weights)))
        contours, _ = cv.findContours(support.astype(np.uint8), cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
        contour = contours[0]
        perimeter = cv.arcLength(contour, True)
        circularity = 4 * np.pi * cv.contourArea(contour) / perimeter**2 if perimeter else 0
        peak = int(roi[support].max())
        surround = image[y - 1:y + h + 1, x - 1:x + w + 1]
        rim = labels[y - 1:y + h + 1, x - 1:x + w + 1] != label
        contrast = float(peak - np.median(surround[rim]))
        if contrast >= 12:
            shapes.append(MarkerShape(area, (x, y, w, h), float(circularity),
                                      max(w, h) / min(w, h), peak,
                                      tuple(map(float, centroids[label])), weighted, contrast))
    if len(shapes) > 32:
        raise ValueError("marker observation ambiguous: unexpected blob count")
    return shapes
