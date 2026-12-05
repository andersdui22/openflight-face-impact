"""In-memory Club Studio upload adapter for the protected camera setup route."""

from flask import request

from .club_mesh_candidate import import_club_mesh_candidate
from .club_mesh_import import MAX_MESH_BYTES

_FORMATS = frozenset(("obj", "stl", "ply", "gltf", "glb"))


def club_mesh_preview():
    """Return unregistered source-space triangles; never read a caller-supplied path."""
    if request.mimetype != "application/octet-stream":
        return {"error": "Expected local mesh bytes"}, 415
    media_format = request.args.get("format")
    if media_format not in _FORMATS:
        return {"error": "Choose OBJ, STL, PLY, GLB or GLTF"}, 422
    length = request.content_length
    if length is None or length == 0:
        return {"error": "Expected nonempty mesh bytes with a known length"}, 400
    if length > MAX_MESH_BYTES:
        return {"error": "Mesh exceeds the 8 MiB limit"}, 413
    payload = request.stream.read(length)
    try:
        candidate = import_club_mesh_candidate(payload, media_format, visual_colors=True)
    except (ValueError, OverflowError):
        return {"error": "Unsupported or invalid static triangle mesh"}, 422
    return {
        "sourceSha256": candidate.source_sha256,
        "sourceFormat": candidate.geometry.source_format,
        "units": candidate.geometry.units,
        "vertices": candidate.geometry.vertices,
        "triangles": candidate.geometry.triangles,
        **({"vertexRgb": candidate.preview_rgb} if candidate.preview_rgb is not None else {}),
        "physicallyValidated": candidate.physically_validated,
    }, 200, {"Cache-Control": "no-store"}
