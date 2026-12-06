"""Stateless serialization for an optional local Studio registration review."""

from dataclasses import asdict

from .club_mesh_landmark_registration import (
    LandmarkReviewEvidence,
    MeshLandmarkPair,
    ReviewedMeshScale,
    register_club_mesh_landmarks,
)
from .club_studio_face_review import _scale_spans, _xyz


def _pairs(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 64:
        raise ValueError("Provide separately labelled fit and held-out pairs")
    pairs = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"landmark_id", "source_xyz", "face_xyz_mm"}:
            raise ValueError("Each pair needs a label, mesh XYZ and independently measured XYZ-mm")
        pairs.append(
            MeshLandmarkPair(
                item["landmark_id"], _xyz(item["source_xyz"]), _xyz(item["face_xyz_mm"])
            )
        )
    return tuple(pairs)


def compute_club_studio_registration(data):
    """Build the measured transform directly from the reviewed inputs."""
    if not isinstance(data, dict) or set(data) != {"mesh_sha256", "scale", "fit", "held_out", "evidence", "confirmed_pairs"}:
        raise ValueError(
            "Provide the current mesh digest, reviewed scale and two groups of paired landmarks"
        )
    if data["confirmed_pairs"] is not True:
        raise ValueError("Confirm independently measured matches and the separate held-out group")
    scale = data["scale"]
    if not isinstance(scale, dict) or set(scale) != {"mesh_sha256", "evidence_id", "review"}:
        raise ValueError("Bind the independently reviewed scale to this mesh digest")
    reference, check = _scale_spans(scale["review"])
    reviewed = ReviewedMeshScale(
        scale["mesh_sha256"],
        scale["evidence_id"],
        reference,
        check,
        scale["review"]["max_error_mm"],
    )
    evidence = data["evidence"]
    if not isinstance(evidence, dict) or set(evidence) - {"face_handedness"} != {
        "measurement_frame_id",
        "fit_evidence_id",
        "held_out_evidence_id",
        "max_error_mm",
    }:
        raise ValueError(
            "Supply the measured frame, independent evidence IDs and an explicit error limit"
        )
    return register_club_mesh_landmarks(
        _pairs(data["fit"]),
        _pairs(data["held_out"]),
        mesh_sha256=data["mesh_sha256"],
        scale=reviewed,
        evidence=LandmarkReviewEvidence(**evidence),
    )


def review_club_studio_registration(data):
    """Check current supplied evidence without storing a profile or claiming measurements."""
    result = compute_club_studio_registration(data)
    reply = asdict(result)
    reply["transform_coordinate_basis"] = "proper_solver_face_frame"
    reply["mesh_to_face_after_scaling"] = {
        "rotation": result.mesh_to_face_after_scaling.rotation.tolist(),
        "translation_mm": result.mesh_to_face_after_scaling.translation_mm.tolist(),
    }
    return reply, 200, {"Cache-Control": "no-store"}
