"""One-pixel software stress cases for an already admissible guided contact estimate."""

import cv2 as cv
import numpy as np

_SHIFTS = ((-1, 0), (1, 0), (0, -1), (0, 1))


def _cases(endpoint, group):
    for dx, dy in _SHIFTS:
        if group == "ball_rim_translation":
            points = [[x + dx, y + dy] for x, y in endpoint["silhouette_rim_px"]]
            yield {**endpoint, "silhouette_rim_px": points}, points
        else:
            for index, marker in enumerate(endpoint["markers"]):
                x, y = marker["xy_px"]
                point = [x + dx, y + dy]
                shifted = list(endpoint["markers"])
                shifted[index] = {**marker, "xy_px": point}
                yield {**endpoint, "markers": shifted}, [point]


def review_contact_pixel_sensitivity(endpoints, image_size, nominal, evaluate):
    """Report one-axis/one-endpoint stress separately from the contact phase spread."""
    width, height = image_size
    groups = {}
    anchor = np.array([nominal["x_mm"], nominal["y_mm"]])
    for group in ("single_marker_shift", "ball_rim_translation"):
        valid = []
        attempted = 0
        for index, endpoint in enumerate(endpoints):
            for shifted, points in _cases(endpoint, group):
                attempted += 1
                if any(not (0 <= x < width and 0 <= y < height) for x, y in points):
                    continue
                inputs = list(endpoints)
                inputs[index] = shifted
                try:
                    result = evaluate(inputs)
                except (ValueError, cv.error, np.linalg.LinAlgError):  # pylint: disable=no-member
                    continue
                if result is not None:
                    valid.append([result["x_mm"], result["y_mm"]])
        groups[group] = {
            "attempted": attempted, "supported": len(valid),
            "max_shift_mm": float(np.max(np.linalg.norm(np.asarray(valid) - anchor, axis=1)))
            if valid else None,
        }
    return {
        "step_px": 1, "physically_validated": False,
        "method": "one_axis_one_endpoint_pixel_stress", "groups": groups,
    }
