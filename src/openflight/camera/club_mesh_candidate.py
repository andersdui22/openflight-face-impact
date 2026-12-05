"""A common entry point for unregistered local club mesh geometry."""

from dataclasses import dataclass
from hashlib import sha256

from .club_mesh_gltf import parse_gltf
from .club_mesh_import import TriangleMesh, VertexRgb, parse_club_mesh, parse_club_ply_preview


@dataclass(frozen=True)
class ClubMeshCandidate:
    geometry: TriangleMesh
    source_sha256: str
    minimum_xyz: tuple[float, float, float]
    maximum_xyz: tuple[float, float, float]
    physically_validated: bool = False
    preview_rgb: tuple[VertexRgb, ...] | None = None


def import_club_mesh_candidate(data: bytes, source_format: str, *, visual_colors=False) -> ClubMeshCandidate:
    """Parse local bytes without registering a physical mode, size or face frame."""
    if not isinstance(source_format, str):
        raise ValueError("Choose OBJ, STL, PLY, GLB or GLTF")
    normalized = source_format.lower().removeprefix(".")
    vertex_rgb = None
    if normalized == "ply" and visual_colors:
        mesh, vertex_rgb = parse_club_ply_preview(data)
    else:
        mesh = (parse_gltf(data, format=normalized) if normalized in ("glb", "gltf")
                else parse_club_mesh(data, normalized))
    axes = tuple(zip(*mesh.vertices))
    return ClubMeshCandidate(
        mesh, sha256(data).hexdigest(),
        tuple(min(axis) for axis in axes), tuple(max(axis) for axis in axes),
        preview_rgb=vertex_rgb,
    )
