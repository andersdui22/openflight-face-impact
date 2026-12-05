"""A common entry point for unregistered local club mesh geometry."""

from dataclasses import dataclass
from hashlib import sha256

from .club_mesh_gltf import parse_gltf
from .club_mesh_import import TriangleMesh, parse_club_mesh


@dataclass(frozen=True)
class ClubMeshCandidate:
    geometry: TriangleMesh
    source_sha256: str
    minimum_xyz: tuple[float, float, float]
    maximum_xyz: tuple[float, float, float]
    physically_validated: bool = False


def import_club_mesh_candidate(data: bytes, source_format: str) -> ClubMeshCandidate:
    """Parse local bytes without registering a physical mode, size or face frame."""
    if not isinstance(source_format, str):
        raise ValueError("Choose OBJ, STL, PLY, GLB or GLTF")
    normalized = source_format.lower().removeprefix(".")
    mesh = (parse_gltf(data, format=normalized) if normalized in ("glb", "gltf")
            else parse_club_mesh(data, normalized))
    axes = tuple(zip(*mesh.vertices))
    return ClubMeshCandidate(
        mesh, sha256(data).hexdigest(),
        tuple(min(axis) for axis in axes), tuple(max(axis) for axis in axes),
    )
