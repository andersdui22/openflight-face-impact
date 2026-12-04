"""Finite-face metric impact geometry; requires calibrated 3D hypotheses.

Face-local axes are +X toward the toe, +Y toward the top, and +Z out of the
face, with the origin at its measured center. Curved faces use an explicit
separable circular sag (bulge along X, roll along Y), not generic driver
dimensions or an assertion that the modeled surface is exact. This module
does not estimate depth, pose, contact time, or calibration from a video.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .club_face_model import ClubFaceModel, FaceSurface
from .rigid_frame import RigidFrameTransform


@dataclass(frozen=True)
class ContactHypothesis:
    """One same-time calibrated camera-space ball center and clubface pose."""

    camera_from_face: RigidFrameTransform
    ball_center_camera_mm: np.ndarray

    def __post_init__(self):
        center = np.asarray(self.ball_center_camera_mm)
        if (
            not isinstance(self.camera_from_face, RigidFrameTransform)
            or center.shape != (3,)
            or center.dtype.kind not in "iuf"
            or not np.isfinite(center).all()
            or center[2] <= 0
        ):
            raise ValueError("contact requires a rigid pose and finite camera-space XYZ mm")
        center = center.astype(float, copy=True)
        center.setflags(write=False)
        object.__setattr__(self, "ball_center_camera_mm", center)


@dataclass(frozen=True)
class MetricImpact:
    """A model estimate and envelope of supplied scenarios, not a confidence interval."""

    x_mm: float
    y_mm: float
    radial_mm: float
    xyz_camera_mm: tuple[float, float, float]
    x_bounds_mm: tuple[float, float]
    y_bounds_mm: tuple[float, float]
    radial_bounds_mm: tuple[float, float]
    hypothesis_count: int
    physically_validated: bool = False


def _cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def _strictly_inside(outline, point):
    edges = np.roll(outline, -1, axis=0) - outline
    return bool(np.all(_cross(edges, point - outline) > 1e-8))


def _outline_vertices(values):
    polygon = np.asarray(values)
    if (
        polygon.ndim != 2 or polygon.shape[1] != 2 or not 3 <= len(polygon) <= 32
        or polygon.dtype.kind not in "iuf" or not np.isfinite(polygon).all()
    ):
        return None
    polygon = polygon.astype(float)
    if np.sum(_cross(polygon, np.roll(polygon, -1, axis=0))) < 0:
        polygon = polygon[::-1]
    # All non-edge vertices must lie strictly inside every directed half-plane.
    for i, point in enumerate(polygon):
        j = (i + 1) % len(polygon)
        others = np.delete(polygon, (i, j), axis=0)
        if np.any(_cross(polygon[j] - point, others - point) <= 1e-8):
            return None
    return polygon if _strictly_inside(polygon, np.zeros(2)) else None


def _sag(xy, radii):
    ratio = xy / radii
    roots = np.sqrt(1. - ratio**2)
    height = -np.sum(xy * ratio / (roots + 1.))
    return height, -ratio / roots, -(1. / radii) / roots**3


def _curved_point(center, radii):
    if center[2] <= 0:
        return None
    xy = np.zeros(2)
    # The outward sag is concave. Above its apex, squared distance to
    # the surface is strictly convex, so any converged interior root is unique.
    for _ in range(40):
        height, slope, curvature = _sag(xy, radii)
        depth = height - center[2]
        gradient = xy - center[:2] + depth * slope
        if np.linalg.norm(gradient) < 1e-6:
            return np.r_[xy, height], np.r_[-slope, 1.]
        hessian = np.eye(2) + np.outer(slope, slope) + np.diag(depth * curvature)
        step = np.linalg.solve(hessian, gradient)
        distance = np.sum((xy - center[:2])**2) + depth**2
        for exponent in range(32):
            trial = xy - step / 2**exponent
            if np.any(np.abs(trial) >= radii):
                continue
            trial_height, _, _ = _sag(trial, radii)
            trial_distance = np.sum((trial - center[:2])**2) + (trial_height - center[2])**2
            if trial_distance <= distance:
                xy = trial
                break
        else:
            return None
    return None


def _contact(hypothesis, outline, radii, ball_radius, tolerance):
    pose = hypothesis.camera_from_face
    center = pose.inverse().apply(hypothesis.ball_center_camera_mm[None, :])[0]
    if radii is None:
        point, normal = np.r_[center[:2], 0.], np.array([0., 0., 1.])
    else:
        solution = _curved_point(center, radii)
        if solution is None:
            return None
        point, normal = solution
    offset = center - point
    if (
        not _strictly_inside(outline, point[:2])
        or np.dot(offset, normal) <= 0
        or abs(np.linalg.norm(offset) - ball_radius) > tolerance
    ):
        return None
    camera_xyz = pose.apply(point[None, :])[0]
    return (point[:2], camera_xyz) if camera_xyz[2] > 0 else None


def _key(hypothesis):
    pose = hypothesis.camera_from_face
    return (
        pose.rotation.tobytes(), pose.translation_mm.tobytes(),
        hypothesis.ball_center_camera_mm.tobytes(),
    )


def _radii(face, outline):
    if face.surface is FaceSurface.PLANAR:
        return None
    if face.bulge_radius_mm is None or face.roll_radius_mm is None:
        raise ValueError("curved face requires both radii")
    radii = np.array([face.bulge_radius_mm, face.roll_radius_mm])
    if np.any(np.abs(outline) >= radii):
        raise ValueError("outline exceeds curvature model")
    return radii


def _scenarios(nominal, alternatives):
    if not isinstance(alternatives, (list, tuple)) or not 2 <= len(alternatives) <= 32:
        return ()
    hypotheses = (nominal, *alternatives)
    if not all(isinstance(item, ContactHypothesis) for item in hypotheses):
        return ()
    unique = {_key(hypothesis): hypothesis for hypothesis in hypotheses}
    return tuple(unique.values()) if len(unique) >= 3 else ()


def estimate_face_impact(  # pylint: disable=too-many-arguments
    face: ClubFaceModel,
    outline_xy_mm,
    ball_radius_mm: float,
    nominal: ContactHypothesis,
    alternatives,
    *,
    tangency_tolerance_mm: float,
    max_spread_mm: float,
) -> MetricImpact | None:
    """Abstain unless every supplied scenario supports interior sphere tangency.

    The caller must supply a nominal calibrated contact hypothesis and at
    least two distinct alternatives representing its uncertainty (such as
    contact-bracket and calibration variations). Every alternate must admit
    contact and fit within the supplied Euclidean diameter budget. The
    returned ranges are only the envelope of those hypotheses, not a
    statistical interval or a guarantee about unmodeled error.
    """
    hypotheses = _scenarios(nominal, alternatives)
    if not hypotheses or not isinstance(face, ClubFaceModel) or not face.geometry_known:
        return None
    limits = (ball_radius_mm, tangency_tolerance_mm, max_spread_mm)
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float))
        or not np.isfinite(value) or value <= 0 for value in limits
    ) or tangency_tolerance_mm >= ball_radius_mm:
        return None
    try:
        outline = _outline_vertices(outline_xy_mm)
        if outline is None:
            return None
        radii = _radii(face, outline)
        contacts = [
            _contact(item, outline, radii, ball_radius_mm, tangency_tolerance_mm)
            for item in hypotheses
        ]
    except (ValueError, np.linalg.LinAlgError, FloatingPointError):
        return None
    accepted = [contact for contact in contacts if contact is not None]
    xy = np.asarray([contact[0] for contact in accepted])
    if len(accepted) != len(hypotheses) or np.max(
        np.linalg.norm(xy[:, None] - xy, axis=-1)
    ) > max_spread_mm:
        return None
    radial = np.linalg.norm(xy, axis=1)
    return MetricImpact(
        x_mm=float(xy[0, 0]),
        y_mm=float(xy[0, 1]),
        radial_mm=float(radial[0]),
        xyz_camera_mm=tuple(contacts[0][1].tolist()),
        x_bounds_mm=(float(xy[:, 0].min()), float(xy[:, 0].max())),
        y_bounds_mm=(float(xy[:, 1].min()), float(xy[:, 1].max())),
        radial_bounds_mm=(float(radial.min()), float(radial.max())),
        hypothesis_count=len(contacts),
    )
