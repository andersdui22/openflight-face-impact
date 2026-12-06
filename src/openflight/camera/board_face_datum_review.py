"""Map independently measured board-frame face landmarks into a review-only face datum."""

from dataclasses import dataclass
from math import dist

import numpy as np

from .board_curved_tangent import fit_reviewed_curved_tangent
from .club_mesh_face_geometry import (
    MeasuredMeshSpan,
    MeshFaceAxes,
    MeshFaceCandidate,
    _face_transform,
    _points,
    _positive,
    _residuals,
    _xy_coverage,
)
from .club_studio_outline import review_studio_outline
from .real_shot_marker_geometry_sidecar import marker_sidecar_matches_profile

# Reuse Studio's bounded surface solver rather than creating a different geometry model.
# pylint: disable=protected-access


@dataclass(frozen=True)
class BoardFaceEvidence:
    """Independent same-assembly face and scale measurements, in board XYZ mm."""

    recording_id: str
    fit_evidence_id: str
    check_evidence_id: str
    scale_evidence_id: str
    axes: MeshFaceAxes
    fit: tuple
    held_out: tuple
    perimeter: tuple
    physical_scale_check: MeasuredMeshSpan
    surface: str
    max_error_mm: float


def _check_data(evidence, sidecar):
    if (not isinstance(evidence, BoardFaceEvidence)
            or evidence.recording_id != sidecar["recording_id"]):
        raise ValueError("Face measurements must match the same rigid board-and-club recording")
    ids = (evidence.fit_evidence_id, evidence.check_evidence_id, evidence.scale_evidence_id)
    if not all(isinstance(item, str) and item.strip() for item in ids) or len(set(ids)) != 3:
        raise ValueError("Use separate surface-fit, held-out and scale evidence")
    if evidence.surface not in ("planar", "curved"):
        raise ValueError("Choose planar or curved face geometry")
    if (not isinstance(evidence.axes, MeshFaceAxes)
            or evidence.axes.face_handedness not in ("left", "right")):
        raise ValueError("Confirm the physical club hand and face axes")


def _scale_check(span, limit):
    if not isinstance(span, MeasuredMeshSpan):
        raise ValueError("An independent physical scale check is required")
    ends = _points(span.endpoints, (2, 2), "physical scale check")
    measured = _positive(span.measured_mm, "measured check span")
    if measured < 10 * limit:
        raise ValueError("Physical scale check is too short for the stated error budget")
    error = abs(dist(*ends) - measured)
    if error > limit:
        raise ValueError("Independent physical span disagrees with checkerboard millimeters")
    return ends, error


def _fit_surface(evidence, limit):
    fit = _points(evidence.fit, (8, 64), "surface fit")
    held = _points(evidence.held_out, (4, 32), "independent check")
    perimeter = _points(evidence.perimeter, (4, 24), "perimeter")
    axes = evidence.axes
    scale_points, scale_error = _scale_check(evidence.physical_scale_check, limit)
    axis_points = _points([axes.origin_xyz, axes.toe_xyz, axes.crown_xyz, axes.outward_xyz],
                          (4, 4), "face axes")
    if set(map(tuple, held)) & set(map(tuple, np.vstack((fit, scale_points, axis_points)))):
        raise ValueError("Check points cannot define the fitted surface, axes or physical scale")
    if set(map(tuple, perimeter)) & set(map(tuple, np.vstack((fit, held)))):
        raise ValueError("Keep the perimeter separate from the fit and check observations")
    transform = _face_transform(axes, 1.0)
    radii = None
    if evidence.surface == "curved":
        transform, radii = fit_reviewed_curved_tangent(transform, fit, residual_limit_mm=limit)
        sight = np.asarray(axes.outward_xyz) - np.asarray(axes.origin_xyz)
        if float(sight @ transform.rotation[2]) < .7 * np.linalg.norm(sight):
            raise ValueError("Curved tangent disagrees with the independently confirmed face side")
    local_fit, local_held = transform.apply(fit), transform.apply(held)
    for group in (local_fit, local_held):
        _xy_coverage(group)
    if radii is not None and np.any(np.abs(local_held[:, :2]) >= radii):
        raise ValueError("Held-out points are outside the reviewed curved surface domain")
    rms = float(np.sqrt(np.mean(_residuals(local_fit, radii) ** 2)))
    worst = float(np.max(np.abs(_residuals(local_held, radii))))
    if rms > limit or worst > limit:
        raise ValueError("Face surface disagrees with independent board-frame observations")
    bulge, roll = map(float, radii) if radii is not None else (None, None)
    surface = MeshFaceCandidate(
        transform, 1.0, scale_error, rms, worst, evidence.surface, bulge, roll,
    )
    return surface, review_studio_outline(surface, perimeter, np.vstack((fit, held)), limit)


def review_board_face_surface(evidence):
    """Review independently observed surface evidence without storing a profile."""
    limit = _positive(evidence.max_error_mm, "face surface error budget")
    return _fit_surface(evidence, limit)


def review_board_face_datum(sidecar, profile, evidence, *, player_id, club_id):
    """Prepare a separate candidate without altering the measured marker sidecar or club."""
    matches = marker_sidecar_matches_profile(sidecar, profile, player_id=player_id, club_id=club_id)
    if not matches:
        raise ValueError("Checkerboard marker geometry is stale or mismatched")
    _check_data(evidence, sidecar)
    surface, outline = review_board_face_surface(evidence)
    points = sidecar["markers_by_reference_index"]
    transform = surface.model_to_face_after_scaling
    xyz = transform.apply([row["xyz_board_mm"] for row in points])
    if evidence.axes.face_handedness == "right":
        xyz[:, 0] *= -1
    return {
        "schema": "openflight-board-face-datum-review-v1",
        "recording_id": evidence.recording_id,
        "marker_candidate_file_sha256": sidecar["candidate_file_sha256"],
        "face_handedness": evidence.axes.face_handedness,
        "centre_xyz_board_mm": list(evidence.axes.origin_xyz),
        "proper_board_to_face_rotation": transform.rotation.tolist(),
        "proper_board_to_face_translation_mm": transform.translation_mm.tolist(),
        "anatomical_marker_positions": [
            {"marker_id": row["marker_id"], "xyz_face_mm": point.tolist()}
            for row, point in zip(points, xyz, strict=True)
        ],
        "surface": surface.surface,
        "bulge_radius_mm": surface.bulge_radius_mm,
        "roll_radius_mm": surface.roll_radius_mm,
        "fit_rms_mm": surface.fit_rms_mm,
        "held_out_max_error_mm": surface.held_out_max_error_mm,
        "scale_check_error_mm": surface.scale_check_error_mm,
        "outline_review": outline,
        "metric_impact_ready": False,
        "physically_validated": False,
    }
