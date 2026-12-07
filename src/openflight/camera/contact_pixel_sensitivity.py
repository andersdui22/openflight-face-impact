"""One-pixel software stress cases for an already admissible guided contact estimate."""

import cv2 as cv
import numpy as np

# pylint: disable=no-member

_SHIFTS = ((-1, 0), (1, 0), (0, -1), (0, 1))


def _radial_model(points):
    values = np.asarray(points, dtype=float)
    if values.ndim != 2 or values.shape[1] != 2 or len(values) < 5 or not np.isfinite(values).all():
        return None
    try:
        # Center the fitted image ellipse, not the sample centroid of an incomplete arc.
        center, axes, _ = cv.fitEllipse(values.astype(np.float32))
    except cv.error:
        return None
    vectors = values - center
    radii = np.linalg.norm(vectors, axis=1)
    if (
        not np.isfinite((*center, *axes)).all()
        or min(axes) <= 2 or min(radii) <= 1
        or np.any(center <= values.min(axis=0)) or np.any(center >= values.max(axis=0))
    ):
        return None
    return values, vectors / radii[:, None]


def radial_rim_scenarios(points):
    """Generate two artificial one-pixel stress cases, never observed points."""
    model = _radial_model(points)
    for step in (-1, 1):
        if model is None:
            yield None
        else:
            values, directions = model
            yield (values + step * directions).tolist()


def rim_quadrant_omissions(points):
    """Drop each occupied camera-image quadrant after locating the fitted centre."""
    model = _radial_model(points)
    if model is None:
        return
    values, directions = model
    sectors = (directions[:, 0] >= 0).astype(int) + 2 * (directions[:, 1] >= 0)
    for sector in np.unique(sectors):
        yield values[sectors != sector].tolist()


def _radial_cases(endpoint):
    for points in radial_rim_scenarios(endpoint["silhouette_rim_px"]):
        yield (None, ()) if points is None else ({**endpoint, "silhouette_rim_px": points}, points)



def _joint_translation(endpoint, dx, dy, *, rim_side):
    if not endpoint["markers"]:
        return None, ()
    markers = [{**marker, "xy_px": [marker["xy_px"][0] + dx, marker["xy_px"][1] + dy]}
               for marker in endpoint["markers"]]
    rim = [[x + rim_side * dx, y + rim_side * dy] for x, y in endpoint["silhouette_rim_px"]]
    return {**endpoint, "markers": markers, "silhouette_rim_px": rim}, [
        *rim, *(marker["xy_px"] for marker in markers),
    ]


def _cases(endpoint, group):
    if group == "ball_rim_radial":
        yield from _radial_cases(endpoint)
        return
    for dx, dy in _SHIFTS:
        if group in ("common_marker_rim_translation", "opposing_marker_rim_translation"):
            yield _joint_translation(
                endpoint, dx, dy, rim_side=1 if group.startswith("common") else -1,
            )
        elif group == "ball_rim_translation":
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
    for group in (
        "single_marker_shift", "ball_rim_translation", "ball_rim_radial",
        "common_marker_rim_translation", "opposing_marker_rim_translation",
    ):
        valid = []
        attempted = 0
        for index, endpoint in enumerate(endpoints):
            for shifted, points in _cases(endpoint, group):
                attempted += 1
                if shifted is None or any(
                    not (0 <= x < width and 0 <= y < height) for x, y in points
                ):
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

def _paired_cases(endpoints, group):
    if group == "same_ball_rim_size":
        alternatives = [tuple(radial_rim_scenarios(endpoint["silhouette_rim_px"]))
                        for endpoint in endpoints]
        for rims in zip(*alternatives, strict=True):
            if any(rim is None for rim in rims):
                yield None, ()
                continue
            yield [
                {**endpoint, "silhouette_rim_px": rim}
                for endpoint, rim in zip(endpoints, rims, strict=True)
            ], [point for rim in rims for point in rim]
        return
    for dx, dy in _SHIFTS:
        shifts = (
            (dx, dy), (-dx, -dy) if group == "opposite_endpoint_relative_translation" else (dx, dy)
        )
        rim_side = 1 if group == "same_whole_frame_translation" else -1
        variants = [_joint_translation(endpoint, *shift, rim_side=rim_side)
                    for endpoint, shift in zip(endpoints, shifts, strict=True)]
        if any(variant is None for variant, _ in variants):
            yield None, ()
        else:
            yield [variant for variant, _ in variants], [
                point for _, points in variants for point in points
            ]


def _paired_group(endpoints, bounds, anchor, evaluate, group):
    attempted, shifts = 0, []
    width, height = bounds
    for variant, points in _paired_cases(endpoints, group):
        attempted += 1
        if variant is None or any(not (0 <= x < width and 0 <= y < height) for x, y in points):
            continue
        try:
            result = evaluate(variant)
        except (ValueError, cv.error, np.linalg.LinAlgError):
            continue
        if result is not None:
            position = np.array([result["x_mm"], result["y_mm"]])
            shifts.append(float(np.linalg.norm(position - anchor)))
    return {
        "attempted": attempted, "supported": len(shifts), "max_shift_mm": max(shifts, default=None),
    }


def review_paired_contact_pixel_sensitivity(endpoints, image_size, nominal, evaluate):
    """Check coherent hypothetical errors across both endpoints, without replacing them."""
    if len(endpoints) != 2:
        raise ValueError("The coupled software stress check needs two contact endpoints")
    anchor = np.array([nominal["x_mm"], nominal["y_mm"]])
    return {
        "step_px": 1, "physically_validated": False,
        "method": "two_endpoint_coupled_pixel_stress",
        "groups": {
            group: _paired_group(endpoints, image_size, anchor, evaluate, group)
            for group in (
                "same_whole_frame_translation", "same_relative_translation",
                "opposite_endpoint_relative_translation", "same_ball_rim_size",
            )
        },
    }
