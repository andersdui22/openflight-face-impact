"""Review a selected sole from a transient multipart upload of the exact source mesh."""

import json

from flask import request
from werkzeug.exceptions import (
    BadRequest,
    HTTPException,
    RequestEntityTooLarge,
    UnsupportedMediaType,
)

from .club_mesh_import import MAX_MESH_BYTES
from .club_mesh_sole_review import review_original_studio_sole

_MAX_EVIDENCE_BYTES = 64 * 1024


def read_studio_mesh_review_upload(evidence_limit=_MAX_EVIDENCE_BYTES):
    """Read one bounded, original local mesh and its separately supplied evidence."""
    if request.mimetype != "multipart/form-data":
        raise UnsupportedMediaType("Select the original local mesh and registration evidence")
    length = request.content_length
    if not length:
        raise BadRequest("Expected a bounded mesh upload")
    if length > MAX_MESH_BYTES + evidence_limit + 4096:
        raise RequestEntityTooLarge("Original mesh or registration exceeds the review size limit")
    if (set(request.files) != {"mesh"} or len(request.files.getlist("mesh")) != 1
            or set(request.form) != {"evidence"} or len(request.form.getlist("evidence")) != 1):
        raise BadRequest("Supply one original mesh and the sole review evidence")
    payload = request.files["mesh"].stream.read(MAX_MESH_BYTES + 1)
    evidence = request.form["evidence"]
    if not payload:
        raise BadRequest("Choose a nonempty original mesh")
    if len(payload) > MAX_MESH_BYTES or len(evidence.encode()) > evidence_limit:
        raise RequestEntityTooLarge("Original mesh or registration exceeds the review size limit")
    return (payload, request.args.get("format")), json.loads(evidence)


def club_studio_sole_review():
    """Recompute the original patch; never store the file or accept a rendered preview."""
    try:
        source, evidence = read_studio_mesh_review_upload()
        result = review_original_studio_sole(*source, evidence)
    except HTTPException as error:
        return {"error": error.description}, error.code
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        return {"error": str(error)}, 422
    return {
        "schema": "openflight-studio-sole-review-v1",
        "mesh_sha256": result.mesh_sha256,
        "measurement_frame_id": result.measurement_frame_id,
        "face_handedness": result.face_handedness,
        "triangle_indexes": result.triangle_indexes,
        "vertex_count": len(result.vertices_face_mm),
        "registration_max_check_mm": result.registration_max_check_mm,
        "archived": False,
        "physically_validated": False,
    }, 200, {"Cache-Control": "no-store"}
