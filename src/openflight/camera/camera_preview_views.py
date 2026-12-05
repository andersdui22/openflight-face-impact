"""Independent diagnostic views of one immutable camera raster."""

from dataclasses import dataclass

import cv2 as cv
import numpy as np

from .experimental_face_markers import extract_offline_marker_components

# OpenCV members are supplied by the native extension.
# pylint: disable=no-member


@dataclass(frozen=True)
class PreviewView:
    """Immutable view settings, also suitable for a preview cache key."""

    view: str = "raw"
    marker_level: int = 200
    ball_edge: int = 60
    face_edge: int = 80


def preview_view_options(query):
    """Parse only bounded display controls; do not touch camera or tracker settings."""
    view = query.get("view", "raw")
    if view not in ("raw", "marker", "ball", "tracking", "calibration"):
        raise ValueError("Invalid camera preview view")
    fields = {}
    for key, default, limits in (
        ("marker_level", 200, (1, 254)), ("ball_edge", 60, (10, 200)), ("face_edge", 80, (10, 200)),
    ):
        value = int(query.get(key, default))
        if not limits[0] <= value <= limits[1]:
            raise ValueError(f"Invalid camera preview {key}")
        fields[key] = value
    return PreviewView(view, **fields)


def _edges(luma, high):
    adjusted = cv.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(luma)
    blurred = cv.GaussianBlur(adjusted, (5, 5), 0)
    return cv.Canny(blurred, high // 2, high)


def _round_contours(edges):
    contours, _ = cv.findContours(edges, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_NONE)
    radii = (5, min(edges.shape) / 4)
    for contour in contours:
        if len(contour) < 12:
            continue
        cx, cy, width, height = cv.boundingRect(contour)
        if (cx <= 1 or cy <= 1 or cx + width >= edges.shape[1] - 1
                or cy + height >= edges.shape[0] - 1):
            continue
        perimeter = cv.arcLength(contour, True)
        area = cv.contourArea(contour)
        if perimeter <= 0 or 4 * np.pi * area / perimeter**2 < 0.62:
            continue
        center, axes, angle = cv.fitEllipse(contour)
        if (min(axes) / 2 >= radii[0] and max(axes) / 2 <= radii[1]
                and min(axes) / max(axes) >= 0.78):
            yield center, axes, angle


def _marker_components(luma, threshold):
    return extract_offline_marker_components(
        luma, threshold=threshold, min_area_px=3, max_area_px=160,
    )


def _luma(image):
    return image if image.ndim == 2 else cv.cvtColor(image, cv.COLOR_BGR2GRAY)


def _draw_tracking(luma, options, ball_edges):
    overlay = cv.cvtColor(luma, cv.COLOR_GRAY2BGR)
    for ellipse in _round_contours(ball_edges):
        cv.ellipse(overlay, ellipse, (255, 200, 30), 1, cv.LINE_AA)
    for shape in _marker_components(luma, options.marker_level):
        point = tuple(round(axis) for axis in shape.weighted_centroid_px)
        cv.drawMarker(overlay, point, (0, 255, 255), cv.MARKER_CROSS, 9, 1)
    return overlay


def _face_outlines(luma, high):
    contours, _ = cv.findContours(_edges(luma, high), cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        if not 0.02 * luma.size <= cv.contourArea(contour) <= 0.75 * luma.size:
            continue
        perimeter = cv.arcLength(contour, True)
        outline = cv.approxPolyDP(contour, 0.018 * perimeter, True)
        if 4 <= len(outline) <= 10 and cv.isContourConvex(outline):
            yield outline


def _draw_calibration(luma, high):
    overlay = cv.cvtColor(luma, cv.COLOR_GRAY2BGR)
    for outline in _face_outlines(luma, high):
        cv.polylines(overlay, [outline], True, (80, 255, 100), 1, cv.LINE_AA)
        moments = cv.moments(outline)
        if moments["m00"]:
            center = tuple(round(moments[key] / moments["m00"]) for key in ("m10", "m01"))
            cv.drawMarker(overlay, center, (80, 255, 100), cv.MARKER_CROSS, 11, 1)
    return overlay


def render_preview_view(image, options):
    """Return a display raster only, never persisted pixels or validated observations.

    The tracking overlay displays single-frame candidates, not tracker IDs.
    Calibration outlines and centroids are unverified image-plane candidates.
    """
    if options.view == "raw":
        return image
    luma = _luma(image)
    if options.view == "marker":
        return cv.threshold(luma, options.marker_level, 255, cv.THRESH_BINARY)[1]
    if options.view == "calibration":
        return _draw_calibration(luma, options.face_edge)
    ball_edges = _edges(luma, options.ball_edge)
    if options.view == "tracking":
        return _draw_tracking(luma, options, ball_edges)
    return ball_edges
