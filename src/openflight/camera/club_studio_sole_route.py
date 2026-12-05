"""Review a selected sole from a transient multipart upload of the exact source mesh."""

import json

from flask import request

from .club_mesh_import import MAX_MESH_BYTES
from .club_mesh_sole_review import review_original_studio_sole

_MAX_EVIDENCE_BYTES = 64 * 1024


def club_studio_sole_review():
    """Recompute the original patch; never store the file or accept a rendered preview."""
    if request.mimetype != "multipart/form-data":
        return {"error": "Select the original local mesh and registration evidence"}, 415
    length = request.content_length
    if not length:
        return {"error": "Expected a bounded mesh upload"}, 400
    if length > MAX_MESH_BYTES + _MAX_EVIDENCE_BYTES + 4096:
        return {"error": "Original mesh or registration exceeds the review size limit"}, 413
    if set(request.files) != {"mesh"} or set(request.form) != {"evidence"}:
        return {"error": "Supply one original mesh and the sole review evidence"}, 400
    payload = request.files["mesh"].stream.read(MAX_MESH_BYTES + 1)
    evidence = request.form["evidence"]
    if not payload:
        return {"error": "Choose a nonempty original mesh"}, 400
    if len(payload) > MAX_MESH_BYTES or len(evidence.encode()) > _MAX_EVIDENCE_BYTES:
        return {"error": "Original mesh or registration exceeds the review size limit"}, 413
    try:
        result = review_original_studio_sole(payload, request.args.get("format"), json.loads(evidence))
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        return {"error": str(error)}, 422
    return {
        "schema": "openflight-studio-sole-review-v1",
        "mesh_sha256": result.mesh_sha256,
        "measurement_frame_id": result.measurement_frame_id,
        "triangle_indexes": result.triangle_indexes,
        "vertex_count": len(result.vertices_face_mm),
        "registration_max_check_mm": result.registration_max_check_mm,
        "archived": False,
        "physically_validated": False,
    }, 200, {"Cache-Control": "no-store"}
