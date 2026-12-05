"""Evaluate a manually picked perimeter inside the current model frame."""

import numpy as np

from .real_shot_metric import _outline_vertices, _sag, _strictly_inside


def _to_face(candidate, points):
    return candidate.model_to_face_after_scaling.apply(
        np.asarray(points) * candidate.mm_per_model_unit,
    )


def review_studio_outline(candidate, perimeter, surface_samples, max_error_mm):
    """Check the polygon and centre without promoting a physical face boundary."""
    xyz = _to_face(candidate, perimeter)
    outline = _outline_vertices(xyz[:, :2])
    if outline is None:
        raise ValueError(
            "Pick a convex, non-crossing perimeter in order; the proposed face centre "
            "must lie strictly inside it",
        )
    sample_xy = _to_face(candidate, surface_samples)[:, :2]
    if not all(_strictly_inside(outline, point) for point in sample_xy):
        raise ValueError("The proposed perimeter must enclose all fit and held-out points")
    if candidate.surface == "curved":
        radii = np.array([candidate.bulge_radius_mm, candidate.roll_radius_mm])
        if np.any(np.abs(xyz[:, :2]) >= radii):
            raise ValueError("A perimeter point is outside the reviewed curved surface domain")
        residual = np.array([z - _sag(np.array([x, y]), radii)[0] for x, y, z in xyz])
    else:
        residual = xyz[:, 2]
    max_residual = float(np.max(np.abs(residual)))
    if not np.isfinite(max_residual) or max_residual > max_error_mm:
        raise ValueError("Perimeter points disagree with the reviewed face surface")
    bounds = np.ptp(outline, axis=0)
    if not np.all(np.isfinite(bounds) & (bounds > 0)):
        raise ValueError("The model outline does not define finite positive chord extents")
    return {
        "heel_to_toe_chord_mm": float(bounds[0]),
        "bottom_to_top_chord_mm": float(bounds[1]),
        "max_perimeter_residual_mm": max_residual,
    }
