"""Conditional, fixed-scale registration of a mesh to measured face-local XYZ."""

import re
from dataclasses import dataclass, field
from math import isfinite

import numpy as np

from .club_mesh_face_geometry import MeasuredMeshSpan, check_measured_mesh_scale
from .real_shot_live_metric_profile import canonical_face_coordinates
from .rigid_frame import RigidFrameTransform


@dataclass(frozen=True)
class ReviewedMeshScale:
    """Independent scale review referring to the exact source mesh bytes."""

    mesh_sha256: str
    evidence_id: str
    reference: MeasuredMeshSpan
    check: MeasuredMeshSpan
    max_error_mm: float


@dataclass(frozen=True)
class MeshLandmarkPair:
    """A specifically identified source-space point and independently measured XYZ-mm point."""

    landmark_id: str
    source_xyz: tuple[float, float, float]
    face_xyz_mm: tuple[float, float, float]


@dataclass(frozen=True)
class LandmarkReviewEvidence:
    """Independent file or review identifiers and the registration error limit."""

    measurement_frame_id: str
    fit_evidence_id: str
    held_out_evidence_id: str
    max_error_mm: float
    face_handedness: str | None = None


@dataclass(frozen=True)
class MeshLandmarkRegistration:
    """Conditional review result; not an approved club or camera calibration."""

    mesh_sha256: str
    measurement_frame_id: str
    scale_evidence_id: str
    fit_evidence_id: str
    held_out_evidence_id: str
    fit_landmark_ids: tuple[str, ...]
    held_out_landmark_ids: tuple[str, ...]
    mm_per_source_unit: float
    scale_check_error_mm: float
    fit_rms_mm: float
    fit_max_error_mm: float
    held_out_rms_mm: float
    held_out_max_error_mm: float
    max_registration_error_mm: float
    mesh_to_face_after_scaling: RigidFrameTransform
    face_handedness: str | None = None

    physically_validated: bool = field(init=False, default=False)
    metric_impact_ready: bool = field(init=False, default=False)

    def apply_to_source(self, points: np.ndarray) -> np.ndarray:
        """Map source XYZ points, applying the fixed reviewed scale exactly once."""
        canonical = self.mesh_to_face_after_scaling.apply(
            _coordinates(points, "Mesh vertices") * self.mm_per_source_unit
        )
        return canonical_face_coordinates(canonical, self.face_handedness)


def _identifier(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or len(value) > 160
    ):
        raise ValueError("Supply exact nonempty evidence, frame and landmark identifiers")
    return value


def _coordinates(coordinates, label):
    values = np.asarray(coordinates)
    if (
        values.ndim != 2
        or values.shape[1] != 3
        or len(values) == 0
        or values.dtype.kind not in "iuf"
        or not np.isfinite(values).all()
        or np.max(np.abs(values)) > 1e9
    ):
        raise ValueError(f"{label} needs finite XYZ coordinates in the supported range")
    return values.astype(float)


def _landmark_arrays(fit, held_out, factor):
    if not 4 <= len(fit) <= 64 or not 3 <= len(held_out) <= 64:
        raise ValueError("Use 4–64 fit pairs and 3–64 separately identified held-out pairs")
    pairs = (*fit, *held_out)
    if not all(isinstance(pair, MeshLandmarkPair) for pair in pairs):
        raise ValueError("Use explicitly identified paired XYZ landmarks")
    ids = tuple(_identifier(pair.landmark_id) for pair in pairs)
    source = _coordinates([pair.source_xyz for pair in pairs], "Mesh landmarks")
    if len(set(ids)) != len(pairs) or len(np.unique(source, axis=0)) != len(pairs):
        raise ValueError("Fit and held-out landmarks must be distinct in ID and mesh position")
    face = _coordinates([pair.face_xyz_mm for pair in pairs], "Measured face landmarks")
    if len(np.unique(face, axis=0)) != len(pairs):
        raise ValueError("Fit and held-out landmarks must have distinct measured positions")
    scaled = _coordinates(source * factor, "Scaled mesh landmarks")
    return ids, source, scaled, face


def _centered(points, rank, budget, label):
    center = points.mean(axis=0)
    centered = points - center
    spread = np.linalg.svd(centered, compute_uv=False) / np.sqrt(len(points))
    if spread[rank - 1] <= max(2 * budget, 1e-6 * spread[0]):
        raise ValueError(
            f"{label} does not resolve {'three' if rank == 3 else 'two'} independent directions"
        )
    return center, centered


def _errors(transform, scaled, face, label, budget):
    errors = np.linalg.norm(transform.apply(scaled) - face, axis=1)
    worst = float(errors.max())
    if not isfinite(worst) or worst > budget:
        raise ValueError(f"{label} disagrees with the fixed-scale rigid registration")
    return float(np.sqrt(np.mean(errors**2))), worst


def register_club_mesh_landmarks(
    fit: tuple[MeshLandmarkPair, ...],
    held_out: tuple[MeshLandmarkPair, ...],
    *,
    mesh_sha256: str,
    scale: ReviewedMeshScale,
    evidence: LandmarkReviewEvidence,
) -> MeshLandmarkRegistration:
    """Fit proper rotation/translation with fixed reviewed scale and check unused pairs.

    The caller must compute the mesh digest and establish actual physical
    correspondences in one declared measured face frame. This routine cannot verify
    that user-supplied labels or measurement provenance are truthful.
    """
    if not isinstance(mesh_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", mesh_sha256):
        raise ValueError("An exact mesh SHA-256 is required")
    if not isinstance(scale, ReviewedMeshScale) or scale.mesh_sha256 != mesh_sha256:
        raise ValueError("The reviewed scale must match the current mesh SHA-256")
    if not isinstance(evidence, LandmarkReviewEvidence):
        raise ValueError("An explicit landmark evidence review is required")
    _identifier(evidence.measurement_frame_id)
    if evidence.face_handedness not in (None, "left", "right"):
        raise ValueError("Choose left or right anatomical club handedness")
    evidence_ids = {
        _identifier(value)
        for value in (scale.evidence_id, evidence.fit_evidence_id, evidence.held_out_evidence_id)
    }
    if len(evidence_ids) != 3:
        raise ValueError("Scale, fit and held-out groups require separate evidence identifiers")
    budget = evidence.max_error_mm
    if (
        isinstance(budget, bool)
        or not isinstance(budget, (int, float))
        or not isfinite(budget)
        or budget <= 0
    ):
        raise ValueError("A finite positive registration error budget is required")
    factor, scale_error = check_measured_mesh_scale(
        scale.reference, scale.check, max_error_mm=scale.max_error_mm
    )
    scale_points = {
        tuple(point) for span in (scale.reference, scale.check) for point in span.endpoints
    }
    if len(scale_points) != 4:
        raise ValueError("The measured scale spans must use four distinct mesh points")

    count = len(fit)
    ids, source, scaled, face = _landmark_arrays(fit, held_out, factor)
    face = canonical_face_coordinates(face, evidence.face_handedness)
    if any(tuple(point) in scale_points for point in source[count:]):
        raise ValueError("Held-out landmarks cannot also establish or check the scale")
    source_center, source_fit = _centered(scaled[:count], 3, budget, "Mesh fit geometry")
    face_center, face_fit = _centered(face[:count], 3, budget, "Measured fit geometry")
    _centered(scaled[count:], 2, budget, "Mesh held-out geometry")
    _centered(face[count:], 2, budget, "Measured held-out geometry")

    left, values, right = np.linalg.svd(source_fit.T @ face_fit / count)
    if values[-1] <= max(budget**2, 1e-9 * values[0]):
        raise ValueError("Paired fit geometry does not resolve a stable rigid orientation")
    rotation = right.T @ left.T
    if np.linalg.det(rotation) <= 0:
        raise ValueError("Paired landmarks imply a reflection, not a proper face frame")
    transform = RigidFrameTransform(rotation, face_center - rotation @ source_center)
    fit_rms, fit_max = _errors(transform, scaled[:count], face[:count], "Fit geometry", budget)
    check_rms, check_max = _errors(
        transform, scaled[count:], face[count:], "Held-out geometry", budget
    )

    return MeshLandmarkRegistration(
        mesh_sha256,
        evidence.measurement_frame_id,
        scale.evidence_id,
        evidence.fit_evidence_id,
        evidence.held_out_evidence_id,
        ids[:count],
        ids[count:],
        factor,
        scale_error,
        fit_rms,
        fit_max,
        check_rms,
        check_max,
        float(budget),
        transform,
        evidence.face_handedness,
    )
