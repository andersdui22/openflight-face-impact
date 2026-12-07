"""Opt-in recommendations from current raw luma and recent host delivery."""

import numpy as np

from .camera_preview_views import _edges, _luma, _marker_components, _round_contours


def _matching_centroids(first, second):
    if not 4 <= len(first) <= 5 or len(first) != len(second):
        return False
    a, b = [np.asarray([row.weighted_centroid_px for row in rows]) for rows in (first, second)]
    distances = np.linalg.norm(a[:, None] - b[None, :], axis=2)
    matches = np.argmin(distances, axis=1)
    aligned = distances[np.arange(len(first)), matches]
    return len(set(matches)) == len(first) and (aligned <= 1.5).all()


def _lowered_marker_candidates(image, options, marker_count):
    if marker_count is None or 4 <= marker_count <= 5 or options.marker_level < 50:
        return None
    # Only recommend a setting when nearby thresholds support the same candidates.
    lo = options.marker_level - 30
    try:
        first = _marker_components(image, lo)
        second = _marker_components(image, lo + 10)
    except ValueError:
        return None
    return second if _matching_centroids(first, second) else None


def _marker_preview_suggestion(image, options, marker_count):
    if _lowered_marker_candidates(image, options, marker_count) is None:
        return {}
    return {"marker_level": options.marker_level - 20}

def _detectors(image, options, suggest_marker_level):
    try:
        marker_count = len(_marker_components(image, options.marker_level))
    except ValueError:
        marker_count = None
    circles = list(_round_contours(_edges(image, options.ball_edge)))
    suggested = (
        _marker_preview_suggestion(image, options, marker_count) if suggest_marker_level else {}
    )
    return {"marker_candidates": marker_count, "round_contour_candidates": len(circles),
            "preview_suggestions": suggested}


def assess_camera_preview(  # pylint: disable=too-many-arguments
    image, options, *, host_fps, nominal_fps, payload_window, suggest_marker_level=True,
):
    """Describe diagnostic evidence, not calibrated timing or physical measurements."""
    image = _luma(image)
    histogram = np.bincount(image.ravel(), minlength=256)
    cumulative = histogram.cumsum()
    low, middle, high = map(int, np.searchsorted(cumulative, image.size * np.array([.05, .5, .95])))
    near_black = float(histogram[:16].sum() / image.size)
    floor_fraction = float(histogram[:2].sum() / image.size)
    uniform_code = int(image[0, 0]) if histogram.max() == image.size else None
    mostly_floor = floor_fraction >= .999
    at_ceiling = float(histogram[250:].sum() / image.size)
    notes = []
    if uniform_code is not None:
        notes.append(f"The latest raw luma image is uniform at code {uniform_code}; it contains no spatial detail.")
    elif mostly_floor:
        notes.append(
            "Almost all raw luminance pixels are at floor codes 0 or 1. Sparse IR dots may still be visible, "
            "but brightening the preview cannot recover missing scene detail."
        )
    elif near_black >= 0.75:
        notes.append(
            "The preview has very dark background detail. For a brighter shot mode, first test "
            "more continuous scene light while preserving the working short-exposure IR profile."
        )
    if at_ceiling >= 0.05:
        notes.append(
            "A large part of this frame is near the luma ceiling. Reduce excessive lighting or "
            "gain before comparing the ball and marker views; the driver clipping point is unknown."
        )
    if host_fps is not None and nominal_fps and host_fps < 0.85 * nominal_fps:
        notes.append(
            "Recent host delivery is below the advertised mode rate. Check delivery before "
            "lengthening exposure. Neither rate measures sensor exposure times."
        )
    if (payload_window and payload_window["frames"] >= 16
            and payload_window["repeated"] / payload_window["frames"] > 0.25):
        notes.append(
            "Many recent payloads are byte-identical. Compare a moving scene before attributing "
            "this to dropped or repeated sensor exposures."
        )
    detectors = _detectors(image, options, suggest_marker_level)
    if detectors["round_contour_candidates"] != 1:
        notes.append(
            "No unique closed round contour in this frame. Keep the stationary ball in view and "
            "check the ball mask; this cannot establish ball position or contact."
        )
    if detectors["preview_suggestions"]:
        notes.append(
            "A lower marker threshold kept four or five candidates stable across two nearby "
            "preview settings in this frame. Test the mask before considering any tracking change."
        )
    return {
        "source": "one_raw_preview_frame",
        "luma": {"p05": low, "median": middle, "p95": high, "near_black_fraction": near_black,
                 "near_ceiling_fraction": at_ceiling, "floor_code_fraction": floor_fraction,
                 "mostly_floor_codes": mostly_floor, "uniform_code": uniform_code},
        "host_delivery_fps": host_fps, "advertised_mode_fps": nominal_fps,
        "payload_window": payload_window, **detectors,
        "suggestions": notes,
        "limitations": (
            "One frame cannot verify focus, motion blur, exposure duration, on-sensor cadence, "
            "true ball identity or impact. Compare several moving frames for those checks."
        ),
    }
