"""Conditional metric ground-reference fit with unused plane checks."""

from dataclasses import dataclass, field

import numpy as np

from .ground_impact import GroundReference
from .rigid_frame import RigidFrameTransform


@dataclass(frozen=True)
class GroundLandmark:
    """One specifically identified, independently measured XYZ-mm point."""

    landmark_id: str
    frame_id: str
    xyz_mm: tuple[float, float, float]


@dataclass(frozen=True)
class GroundReferenceEvidence:
    """Independent inputs in the common metric parent frame."""

    metric_frame_id: str
    fit_evidence_id: str
    held_out_evidence_id: str
    outward_hint: tuple[float, float, float]
    plane_error_mm: float
    near_ball_mm: float


@dataclass(frozen=True)
class GroundReferenceReview:
    """Model references and residuals, not a physical calibration claim."""

    evidence: GroundReferenceEvidence
    fit_landmark_ids: tuple[str, ...]
    held_out_landmark_ids: tuple[str, ...]
    address_ball_id: str
    direction_landmark_ids: tuple[str, str]
    fit_rms_mm: float
    fit_max_error_mm: float
    held_out_rms_mm: float
    held_out_max_error_mm: float
    ball_height_mm: float
    metric_from_ground: RigidFrameTransform
    reference_in_metric_frame: GroundReference
    physically_validated: bool = field(init=False, default=False)


def _identifier(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def _points(landmarks, frame_id):
    if any(
        not _identifier(landmark.landmark_id) or landmark.frame_id != frame_id
        for landmark in landmarks
    ):
        raise ValueError("use named landmarks in the same measured metric frame")
    points = np.asarray([landmark.xyz_mm for landmark in landmarks])
    if (
        points.shape != (len(landmarks), 3)
        or points.dtype.kind not in "iuf"
        or not np.isfinite(points).all()
        or np.max(np.abs(points)) > 1e9
    ):
        raise ValueError("landmarks must provide finite measured XYZ-mm coordinates")
    if len({landmark.landmark_id for landmark in landmarks}) != len(landmarks):
        raise ValueError("fit, held-out, ball and direction landmark IDs must be distinct")
    if len(np.unique(points, axis=0)) != len(landmarks):
        raise ValueError("landmark positions must be distinct")
    return points.astype(float)


def _plane_basis(points, budget, label):
    center = points.mean(axis=0)
    _, spread, axes = np.linalg.svd(points - center, full_matrices=False)
    if spread[1] / np.sqrt(len(points)) <= max(2 * budget, spread[0] * 1e-6):
        raise ValueError(f"{label} landmarks do not resolve two in-plane directions")
    return center, axes[-1, :]


def _residuals(points, center, normal, budget, label):
    distances = np.abs((points - center) @ normal)
    worst = float(distances.max())
    if worst > budget:
        raise ValueError(f"{label} landmarks disagree with the fitted ground plane")
    return float(np.sqrt(np.mean(distances**2))), worst


def _evidence_limits(evidence):
    ids = (evidence.metric_frame_id, evidence.fit_evidence_id, evidence.held_out_evidence_id)
    if not all(map(_identifier, ids)) or evidence.fit_evidence_id == evidence.held_out_evidence_id:
        raise ValueError("use separately identified fit and held-out metric evidence")
    limits = np.asarray([evidence.plane_error_mm, evidence.near_ball_mm])
    if (
        limits.shape != (2,) or limits.dtype.kind not in "iuf"
        or not np.isfinite(limits).all() or limits[0] <= 0 or limits[1] < 0
    ):
        raise ValueError("invalid plane-error budget or near-ball band")
    return float(limits[0]), float(limits[1])


def _orient_normal(normal, outward_hint):
    hint = np.asarray(outward_hint)
    if hint.shape != (3,) or hint.dtype.kind not in "iuf" or not np.isfinite(hint).all():
        raise ValueError("the independently known outward direction must be a finite XYZ vector")
    norm = np.linalg.norm(hint)
    alignment = float(hint @ normal / norm) if np.isfinite(norm) and norm > 1e-9 else 0
    if abs(alignment) < 0.9:
        raise ValueError("ground normal disagrees with the independently known outward direction")
    return normal if alignment > 0 else -normal


def _ground_forward(direction_points, center, normal, budget):
    if np.max(np.abs((direction_points - center) @ normal)) > budget:
        raise ValueError("target-direction landmarks must lie on the reviewed plane")
    forward = direction_points[1] - direction_points[0]
    forward -= (forward @ normal) * normal
    length = np.linalg.norm(forward)
    if length <= 4 * budget:
        raise ValueError("target direction is not resolved at the stated error budget")
    return forward / length


def review_ground_reference(
    fit: tuple[GroundLandmark, ...],
    held_out: tuple[GroundLandmark, ...],
    *,
    address_ball: GroundLandmark,
    direction: tuple[GroundLandmark, GroundLandmark],
    evidence: GroundReferenceEvidence,
) -> GroundReferenceReview:
    """Fit the plane only to fit fiducials, then test unused observations.

    The caller must supply independently calibrated metric points and a known
    outward cue. Output X points from the first direction landmark toward the
    second, Z points outward, and the origin is the address ball's projection.
    This does not infer a plane from image pixels or certify the provenance.
    """
    if len(fit) < 3 or len(held_out) < 3 or len(direction) != 2:
        raise ValueError("use at least three fit and held-out points and a two-point direction")
    budget, band = _evidence_limits(evidence)
    xyz = _points((*fit, *held_out, address_ball, *direction), evidence.metric_frame_id)
    fit_xyz, check_xyz = xyz[:len(fit)], xyz[len(fit):-3]
    ball = xyz[-3]
    center, normal = _plane_basis(fit_xyz, budget, "fit")
    _plane_basis(check_xyz, budget, "held-out")
    normal = _orient_normal(normal, evidence.outward_hint)
    fit_rms, fit_worst = _residuals(fit_xyz, center, normal, budget, "fit")
    check_rms, check_worst = _residuals(check_xyz, center, normal, budget, "held-out")
    height = float((ball - center) @ normal)
    if height <= budget:
        raise ValueError("address ball center is not resolved above the ground plane")
    forward = _ground_forward(xyz[-2:], center, normal, budget)
    origin = ball - height * normal
    transform = RigidFrameTransform(
        np.column_stack((forward, np.cross(normal, forward), normal)), origin,
    )
    for array in (origin, normal, forward, ball):
        array.setflags(write=False)
    return GroundReferenceReview(
        evidence=evidence,
        fit_landmark_ids=tuple(point.landmark_id for point in fit),
        held_out_landmark_ids=tuple(point.landmark_id for point in held_out),
        address_ball_id=address_ball.landmark_id,
        direction_landmark_ids=(direction[0].landmark_id, direction[1].landmark_id),
        fit_rms_mm=fit_rms,
        fit_max_error_mm=fit_worst,
        held_out_rms_mm=check_rms,
        held_out_max_error_mm=check_worst,
        ball_height_mm=height,
        metric_from_ground=transform,
        reference_in_metric_frame=GroundReference(origin, normal, forward, ball, band),
    )
