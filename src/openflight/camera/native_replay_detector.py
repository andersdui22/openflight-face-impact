"""Exact detector settings carried by a recorded automatic native shot."""

_LIMITS = {"threshold": (0, 254), "minimum_area": (25, 100_000), "marker_threshold": (0, 254)}


def _in_range(value, low, high):
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def saved_detector_settings(event):
    """Normalize recorded metadata to tracker kwargs without substituting defaults."""
    settings = event.get("detection_settings") if isinstance(event, dict) else None
    if not isinstance(settings, dict) or any(
        not _in_range(settings.get(key), low, high)
        for key, (low, high) in _LIMITS.items()
    ):
        raise ValueError("The original automatic shot detection settings are unavailable")
    return {
        "ball_threshold": settings["threshold"], "ball_minimum_area": settings["minimum_area"],
        "marker_threshold": settings["marker_threshold"],
    }
