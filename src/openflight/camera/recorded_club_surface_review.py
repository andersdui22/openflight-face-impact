"""Review a surface from separately observed physical points in original board views."""

from math import isfinite

import numpy as np

from .board_face_datum_review import BoardFaceEvidence, _check_data, review_board_face_surface
from .club_mesh_face_geometry import MeasuredMeshSpan, MeshFaceAxes
from .recorded_face_datum_landmarks import _review_observed_landmarks

# Both private entry points are used within the same calibration workflow.
# pylint: disable=protected-access

FACE_AXIS_IDS = ("centre", "toe", "top")
FIT_IDS = tuple(f"surface-{index}" for index in range(1, 9))
CHECK_IDS = tuple(f"check-{index}" for index in range(1, 5))
EDGE_IDS = tuple(f"edge-{index}" for index in range(1, 5))
SCALE_IDS = ("span-start", "span-end")
SURFACE_REVIEW_LANDMARK_IDS = FACE_AXIS_IDS + FIT_IDS + CHECK_IDS + EDGE_IDS + SCALE_IDS
_REVIEW_LIMIT_MM = .75


def _visible_outward(points, camera_centres):
    origin = np.asarray(points["centre"], dtype=float)
    view = np.asarray(camera_centres) - origin
    lengths = np.linalg.norm(view, axis=1)
    if np.min(lengths) <= 1:
        raise ValueError("The original views do not resolve the visible striking side")
    directions = view / lengths[:, None]
    witness = directions.mean(axis=0)
    if np.linalg.norm(witness) < .75 or np.any(directions @ witness < .45):
        raise ValueError("Use fitting views on the same visible striking side")
    # Directional witness only; never use the sightline as the fitted normal.
    return tuple(origin + 20 * witness)


def _surface_evidence(data, recording_id, points, camera_centres):
    model, hand = data.get("surface"), data.get("face_handedness")
    if model not in ("planar", "curved") or hand not in ("left", "right"):
        raise ValueError("Choose planar or curved surface and the actual club hand")
    if data.get("strike_side_confirmed") is not True:
        raise ValueError("Confirm that the original fitting views show the striking side")
    scale = data.get("scale_check")
    if not isinstance(scale, dict) or set(scale) != {"measured_mm", "confirmed_independent"}:
        raise ValueError("Enter an independent physical check span")
    measured = scale["measured_mm"]
    if scale["confirmed_independent"] is not True or not (
        type(measured) in (int, float) and isfinite(measured) and 8 <= measured <= 500
    ):
        raise ValueError("Confirm a separately measured 8–500 mm check span, not the board pitch")
    axes = MeshFaceAxes(*(points[name] for name in FACE_AXIS_IDS),
                        _visible_outward(points, camera_centres), hand)
    return BoardFaceEvidence(
        recording_id, "surface-fit-points", "separate-physical-check-points", "separate-scale-span",
        axes, *(tuple(points[name] for name in group) for group in (FIT_IDS, CHECK_IDS, EDGE_IDS)),
        MeasuredMeshSpan(tuple(points[name] for name in SCALE_IDS), float(measured)),
        model, _REVIEW_LIMIT_MM,
    )


def review_recorded_club_surface(stream, manifest, data):
    """Triangulate separately identified roles, then evaluate an unregistered surface."""
    requested = data.get("landmark_ids")
    if not isinstance(requested, list) or requested != list(SURFACE_REVIEW_LANDMARK_IDS):
        raise ValueError("Missing axis, fit, independent check, outline or scale observations")
    raw, fitting_cameras = _review_observed_landmarks(
        stream, manifest, data, max_landmarks=len(SURFACE_REVIEW_LANDMARK_IDS),
        max_points=len(SURFACE_REVIEW_LANDMARK_IDS), require_distinct_luminance=True,
    )
    points = {row["label"]: tuple(row["xyz_board_mm"]) for row in raw["landmarks"]}
    locations = np.asarray(list(points.values()))
    for index, point in enumerate(locations):
        if np.any(np.linalg.norm(locations[:index] - point, axis=1) <= 2 * _REVIEW_LIMIT_MM):
            raise ValueError("Use separate physical locations for fit, check, axes, edge and scale")
    evidence = _surface_evidence(data, raw["recording_id"], points, fitting_cameras)
    _check_data(evidence, raw)
    surface, outline = review_board_face_surface(evidence)
    transform = surface.model_to_face_after_scaling
    groups = {
        "outline_xy": evidence.perimeter, "fit_xy": evidence.fit, "check_xy": evidence.held_out,
    }
    preview = {}
    for key, group in groups.items():
        xy = transform.apply(group)[:, :2]
        if evidence.axes.face_handedness == "right":
            xy[:, 0] *= -1
        preview[key] = xy.tolist()
    return {
        "schema": "openflight-recorded-club-surface-review-v1",
        "recording_id": raw["recording_id"],
        "camera_identity": raw["camera_identity"],
        "mode": raw["mode"],
        "optics_candidate_file_sha256": raw["optics_candidate_file_sha256"],
        "fit_images": raw["fit_images"],
        "validation_images": raw["validation_images"],
        "surface": surface.surface,
        "max_landmark_check_error_px": max(
            row["evidence"]["held_out_max_error_px"] for row in raw["landmarks"]
        ),
        "scale_check_error_mm": surface.scale_check_error_mm,
        "surface_fit_rms_mm": surface.fit_rms_mm,
        "independent_surface_check_max_error_mm": surface.held_out_max_error_mm,
        "outline_review": outline,
        "review_preview": preview,
        "bulge_radius_mm": surface.bulge_radius_mm,
        "roll_radius_mm": surface.roll_radius_mm,
        "physical_fit_point_ids": list(FIT_IDS),
        "physical_check_point_ids": list(CHECK_IDS),
        "measured_scale_point_ids": list(SCALE_IDS),
        "metric_impact_ready": False,
        "physically_validated": False,
    }
