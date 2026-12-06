"""Conditional metric ground-reference fit with unused plane checks."""

from dataclasses import dataclass, field
from math import asin, degrees, isfinite, radians, sin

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
class GroundDirectionErrorEvidence:
    """Independent 3D endpoint and plane-normal error bounds in the same frame."""

    metric_frame_id: str
    direction_landmark_ids: tuple[str, str]
    endpoint_evidence_ids: tuple[str, str]
    endpoint_error_mm: tuple[float, float]
    independent_normal_evidence_id: str
    normal_error_deg: float


@dataclass(frozen=True)
class GroundDirectionUncertainty:
    """Conditional geometric aperture, not an instrument precision certification."""

    evidence: GroundDirectionErrorEvidence
    projected_span_mm: float
    vector_error_mm: float
    direction_error_deg: float | None
    reason: str | None = None
    physically_validated: bool = field(init=False, default=False)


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
    target_direction_uncertainty: GroundDirectionUncertainty | None = None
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


def _positive_number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return isfinite(value) and value > 0
    except OverflowError:
        return False


def _direction_evidence_inputs(bounds, evidence, direction_ids):
    if (not isinstance(bounds, GroundDirectionErrorEvidence)
            or bounds.metric_frame_id != evidence.metric_frame_id
            or bounds.direction_landmark_ids != direction_ids):
        raise ValueError("direction bounds must match the measured frame and landmarks")
    sources = bounds.endpoint_evidence_ids
    if not isinstance(sources, tuple) or len(sources) != 2:
        raise ValueError("use separately identified direction-endpoint evidence")
    ids = (*sources, bounds.independent_normal_evidence_id,
           evidence.fit_evidence_id, evidence.held_out_evidence_id)
    if not all(map(_identifier, ids)) or len(set(ids)) != len(ids):
        raise ValueError("direction and normal bounds require separate independent evidence")
    errors = bounds.endpoint_error_mm
    if not isinstance(errors, tuple) or len(errors) != 2 or not all(map(_positive_number, errors)):
        raise ValueError("direction endpoints need positive, finite XYZ-mm bounds")
    if not _positive_number(bounds.normal_error_deg) or bounds.normal_error_deg >= 90:
        raise ValueError("normal angular bound must be positive and below 90 degrees")
    total_error = sum(map(float, errors))
    if not isfinite(total_error):
        raise ValueError("combined direction endpoint error must be finite")
    return total_error, radians(bounds.normal_error_deg)


def _review_target_direction(points, normal, direction_ids, evidence, bounds):
    if bounds is None:
        return None
    endpoint_error, normal_angle = _direction_evidence_inputs(bounds, evidence, direction_ids)
    delta = points[1] - points[0]
    projected = delta - (delta @ normal) * normal
    span = float(np.linalg.norm(projected))
    # For unit normals, ||P_true - P_nominal||_2 is sin of their angle.
    # Projection cannot amplify the vector error from either endpoint.
    bound = float(endpoint_error + np.linalg.norm(delta) * sin(normal_angle))
    unresolved = bound >= span
    return GroundDirectionUncertainty(
        bounds, span, bound, None if unresolved else degrees(asin(bound / span)),
        "target_direction_unresolved_at_independent_error_bound" if unresolved else None,
    )


def review_ground_reference(  # pylint: disable=too-many-arguments
    fit: tuple[GroundLandmark, ...],
    held_out: tuple[GroundLandmark, ...],
    *,
    address_ball: GroundLandmark,
    direction: tuple[GroundLandmark, GroundLandmark],
    evidence: GroundReferenceEvidence,
    direction_error_evidence: GroundDirectionErrorEvidence | None = None,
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
    direction_ids = direction[0].landmark_id, direction[1].landmark_id
    target_uncertainty = _review_target_direction(
        xyz[-2:], normal, direction_ids, evidence, direction_error_evidence,
    )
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
        direction_landmark_ids=direction_ids,
        target_direction_uncertainty=target_uncertainty,
        fit_rms_mm=fit_rms,
        fit_max_error_mm=fit_worst,
        held_out_rms_mm=check_rms,
        held_out_max_error_mm=check_worst,
        ball_height_mm=height,
        metric_from_ground=transform,
        reference_in_metric_frame=GroundReference(origin, normal, forward, ball, band),
    )
