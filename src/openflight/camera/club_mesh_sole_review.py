"""Preserve an explicitly reviewed sole patch in its independently measured face frame."""

from dataclasses import dataclass
from itertools import pairwise

import numpy as np

from .club_mesh_candidate import ClubMeshCandidate, import_club_mesh_candidate
from .club_mesh_landmark_registration import MeshLandmarkRegistration
from .club_studio_registration_review import compute_club_studio_registration

_MAX_TRIANGLES = 2048


@dataclass(frozen=True)
class ClubMeshSoleReview:
    """Candidate geometry for ground modeling only, not validation of the physical sole."""

    mesh_sha256: str
    measurement_frame_id: str
    triangle_indexes: tuple[int, ...]
    vertices_face_mm: tuple[tuple[float, float, float], ...]
    registration_max_check_mm: float
    physically_validated: bool = False
    face_handedness: str | None = None


def _selected_surface(triangles, vertices, indexes):
    edge_faces = {}
    edges_per_face = []
    patch_vertices = {}
    for index in indexes:
        corners = [vertices[j] for j in triangles[index]]
        edges = [tuple(sorted(pair)) for pair in pairwise([*corners, corners[0]])]
        face = len(edges_per_face)
        edges_per_face.append(edges)
        for corner in corners:
            patch_vertices.setdefault(corner, None)
        for edge in edges:
            edge_faces.setdefault(edge, []).append(face)
    seen_faces, seen_edges, pending = {0}, set(), [0]
    while pending:
        for edge in edges_per_face[pending.pop()]:
            if edge in seen_edges:
                continue
            seen_edges.add(edge)
            for neighbor in edge_faces[edge]:
                if neighbor not in seen_faces:
                    seen_faces.add(neighbor)
                    pending.append(neighbor)
    if len(seen_faces) != len(indexes):
        raise ValueError("The reviewed sole patch must be a single edge-connected region")
    return np.asarray(tuple(patch_vertices))


def review_registered_mesh_sole(
    mesh: ClubMeshCandidate,
    registration: MeshLandmarkRegistration,
    triangle_indexes: tuple[int, ...],
    *,
    measurement_frame_id: str,
    sole_patch_confirmed: bool,
) -> ClubMeshSoleReview:
    """Map all selected source vertices once; a visual-only mesh cannot supply this model."""
    if sole_patch_confirmed is not True:
        raise ValueError("Confirm the selected surface represents the full contact-capable sole")
    if (not isinstance(mesh, ClubMeshCandidate)
            or not isinstance(registration, MeshLandmarkRegistration)
            or registration.mesh_sha256 != mesh.source_sha256):
        raise ValueError("Use the registration of these exact source mesh bytes")
    if measurement_frame_id != registration.measurement_frame_id:
        raise ValueError("The sole and observed markers must share the measured face frame")
    triangles = mesh.geometry.triangles
    if (not isinstance(triangle_indexes, tuple)
            or not 1 <= len(triangle_indexes) <= _MAX_TRIANGLES
            or any(not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(triangles)
                   for i in triangle_indexes)
            or len(set(triangle_indexes)) != len(triangle_indexes)):
        raise ValueError(f"Select 1–{_MAX_TRIANGLES} distinct original mesh triangles")
    indexes = tuple(sorted(triangle_indexes))
    vertices = _selected_surface(triangles, mesh.geometry.vertices, indexes)
    transformed = registration.apply_to_source(vertices)
    return ClubMeshSoleReview(
        mesh.source_sha256, measurement_frame_id, indexes,
        tuple(tuple(map(float, row)) for row in transformed), registration.held_out_max_error_mm,
        face_handedness=registration.face_handedness,
    )


def review_original_studio_sole(mesh_bytes, media_format, data):
    """Rebuild the registered patch from original mesh bytes and independent measurements."""
    if not isinstance(data, dict) or set(data) != {
        "registration", "triangle_indexes", "measurement_frame_id", "sole_patch_confirmed",
    } or not isinstance(data["triangle_indexes"], list):
        raise ValueError("Provide exact registered mesh evidence and original triangle indexes")
    mesh = import_club_mesh_candidate(mesh_bytes, media_format)
    registration = compute_club_studio_registration(data["registration"])
    return review_registered_mesh_sole(
        mesh, registration, tuple(data["triangle_indexes"]),
        measurement_frame_id=data["measurement_frame_id"],
        sole_patch_confirmed=data["sole_patch_confirmed"],
    )
