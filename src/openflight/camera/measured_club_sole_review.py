"""Supply independently re-measured face-local sole points without a 3D scan."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class MeasuredSolePoint:
    """Named contact-capable sole point observed by an independent measuring procedure."""

    point_id: str
    xyz_face_mm: tuple[float, float, float]


@dataclass(frozen=True)
class MeasuredSoleProtocol:
    """Identity and independent repeat-measurement constraints for a single physical club."""

    measurement_frame_id: str
    primary_evidence_id: str
    repeat_evidence_id: str
    max_point_disagreement_mm: float
    contact_region_confirmed: bool


@dataclass(frozen=True)
class MeasuredSoleReview:
    """Sampled, independently checked inputs; not a fitted surface or validated contact."""

    measurement_frame_id: str
    primary_evidence_id: str
    repeat_evidence_id: str
    point_ids: tuple[str, ...]
    vertices_face_mm: tuple[tuple[float, float, float], ...]
    repeat_rms_mm: float
    repeat_max_mm: float
    physically_validated: bool = False


def _known_id(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 160


def _point_map(points):
    output = {}
    if not 3 <= len(points) <= 64:
        raise ValueError("Supply 3–64 sampled physical sole points")
    for point in points:
        if (not isinstance(point, MeasuredSolePoint) or not _known_id(point.point_id)
                or point.point_id in output or len(point.xyz_face_mm) != 3):
            raise ValueError("Use uniquely named measured sole XYZ points")
        if not all(
            isinstance(axis, (float, int, np.floating, np.integer))
            and not isinstance(axis, (bool, np.bool_)) and np.isfinite(axis)
            for axis in point.xyz_face_mm
        ):
            raise ValueError("Measured sole points must provide finite XYZ millimetres")
        output[point.point_id] = tuple(map(float, point.xyz_face_mm))
    if len(set(output.values())) != len(output):
        raise ValueError("Measured sole point coordinates must be distinct")
    return output


def review_measured_club_sole(primary, independent_repeat, *, protocol):
    """Keep surveyed points exactly; the independent repeat checks them without moving them."""
    if protocol.contact_region_confirmed is not True:
        raise ValueError("Confirm that the points represent the contact-capable sole region")
    if not all(map(_known_id, (protocol.measurement_frame_id, protocol.primary_evidence_id,
                              protocol.repeat_evidence_id))):
        raise ValueError("Identify the shared club coordinate frame and both measurements")
    if protocol.primary_evidence_id == protocol.repeat_evidence_id:
        raise ValueError("Repeat measurements need separately identified evidence")
    budget = protocol.max_point_disagreement_mm
    if not isinstance(budget, (int, float)) or isinstance(budget, bool) or not 0 < budget < np.inf:
        raise ValueError("Provide a finite positive maximum repeat-measurement disagreement")
    measured, repeated = _point_map(primary), _point_map(independent_repeat)
    if measured.keys() != repeated.keys():
        raise ValueError("Repeat the same named physical sole points")
    positions = np.asarray(list(measured.values()))
    spread = np.linalg.svd(positions - positions.mean(axis=0), compute_uv=False)
    if spread[1] / np.sqrt(len(positions)) <= 2 * budget:
        raise ValueError("The sampled sole points do not resolve two in-plane directions")
    errors = np.linalg.norm(np.asarray([repeated[key] for key in measured]) - positions, axis=1)
    if errors.max() > budget:
        raise ValueError("Independent repeat measurements disagree with the original sole points")
    return MeasuredSoleReview(
        protocol.measurement_frame_id, protocol.primary_evidence_id, protocol.repeat_evidence_id,
        tuple(measured), tuple(measured.values()), float(np.sqrt(np.mean(errors**2))),
        float(errors.max()),
    )
