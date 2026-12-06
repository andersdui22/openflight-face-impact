"""Development comparison of two explicit inter-frame contact hypotheses."""

from dataclasses import dataclass, field
from itertools import product
from math import hypot, isfinite
from typing import Literal

import numpy as np

from .club_face_model import FaceSurface
from .real_shot_live_metric import _TANGENCY_BAND_MM, solve_live_contact_bracket
from .real_shot_live_metric_profile import LiveMetricProfile
from .real_shot_metric import ContactHypothesis, MetricImpact, _outline_vertices, _strictly_inside

# pylint: disable=protected-access


@dataclass(frozen=True)
class ContactModelOutcome:
    """One conditional estimate, or the reason this trajectory was withheld."""

    impact: MetricImpact | None
    reason: str | None = None


@dataclass(frozen=True)
class StationaryCenterBound:
    """Only the effect of bounded XYZ ball-center error with an exact planar club chord."""

    x_bounds_mm: tuple[float, float]
    y_bounds_mm: tuple[float, float]
    max_xy_shift_mm: float


@dataclass(frozen=True)
class BallMotionReview:
    """Neither trajectory's result is a selected measurement or a timestamp."""

    endpoint_chord: ContactModelOutcome
    stationary: ContactModelOutcome
    model_comparison: str
    stationary_center_bound: StationaryCenterBound | None
    bound_status: str
    physically_validated: Literal[False] = field(init=False, default=False)
    sensor_contact_time_known: Literal[False] = field(init=False, default=False)


def _model_outcome(profile, left, right):
    try:
        impact = solve_live_contact_bracket(profile, left, right)
    except ValueError as error:
        return ContactModelOutcome(None, str(error))
    return ContactModelOutcome(impact, None if impact else "outline_or_phase_sensitivity")


def _compare(chord, steady):
    if chord is None:
        return "both_models_withheld" if steady is None else "one_model_withheld"
    if steady is None:
        return "one_model_withheld"
    if any(max(a[0], b[0]) > min(a[1], b[1]) for a, b in (
        (chord.x_bounds_mm, steady.x_bounds_mm), (chord.y_bounds_mm, steady.y_bounds_mm),
    )):
        return "disjoint_phase_scenarios"
    return "overlapping_phase_scenarios"


def _planar_bound(profile, before, after, estimated, error):
    if error is None:
        return None, "no_independent_ball_center_bound"
    if estimated is None:
        return None, "stationary_trajectory_withheld"
    first, last = before.camera_from_face, after.camera_from_face
    if profile.face.surface is not FaceSurface.PLANAR or not np.array_equal(
        first.rotation, last.rotation,
    ):
        return None, "requires_fixed_orientation_planar_face"
    center = first.inverse().apply(before.ball_center_camera_mm[None, :])[0]
    travel = first.rotation.T @ (last.translation_mm - first.translation_mm)
    # With a fixed plane orientation, both endpoint gaps shift by <= error.
    start_gap = float(center[2] - profile.ball_radius_mm)
    end_gap = float(start_gap - travel[2])
    if (start_gap - error <= _TANGENCY_BAND_MM or end_gap + error >= -_TANGENCY_BAND_MM
            or center[2] - travel[2] - error <= 0):
        return None, "bound_does_not_preserve_approach_crossing"
    # Local XY = c_xy - v_xy * (c_z - R) / v_z. Each row's Euclidean
    # norm bounds its coordinate, while the largest singular value bounds XY.
    slope_x, slope_y = (float(value / travel[2]) for value in travel[:2])
    x_error = error * hypot(1., slope_x)
    y_error = error * hypot(1., slope_y)
    x_bounds = (estimated.x_mm - x_error, estimated.x_mm + x_error)
    y_bounds = (estimated.y_mm - y_error, estimated.y_mm + y_error)
    outline = _outline_vertices(profile.outline_xy_mm)
    if (outline is None or estimated.xyz_camera_mm[2] <= error
            or not all(_strictly_inside(outline, point) for point in product(x_bounds, y_bounds))):
        return None, "bound_can_leave_measured_front_face"
    return StationaryCenterBound(
        x_bounds, y_bounds, error * hypot(1., slope_x, slope_y),
    ), "conditional_ball_center_only"


def review_contact_ball_motion(
    profile: LiveMetricProfile, before: ContactHypothesis, after: ContactHypothesis, *,
    center_error_mm: float | None = None,
) -> BallMotionReview:
    """Compare two models at the existing gates, without promoting a result.

    Caller must supply the already qualified adjacent departure hypotheses
    and a calibrated profile. The stationary model holds the first observed
    center only for solving club approach through first tangency; it does not
    claim that the observed outgoing ball was stationary. The same club pose
    trajectory, contact band, outline and existing sensitivity gates apply.
    Optional center error must come from an independent XYZ-distance bound,
    not sphere-fit residuals. It bounds just that perturbation under the
    stated fixed-orientation plane model, not measurement uncertainty.
    """
    if not isinstance(profile, LiveMetricProfile) or not all(
        isinstance(value, ContactHypothesis) for value in (before, after)
    ):
        raise ValueError("Provide a calibrated profile and both qualified contact endpoints")
    if center_error_mm is not None and (
        not isinstance(center_error_mm, (float, int)) or isinstance(center_error_mm, bool)
        or not isfinite(center_error_mm) or center_error_mm <= 0
    ):
        raise ValueError("Provide a positive independent XYZ ball-center error in mm")
    left = (before.camera_from_face, before.ball_center_camera_mm)
    chord = _model_outcome(profile, left, (after.camera_from_face, after.ball_center_camera_mm))
    steady = _model_outcome(profile, left, (after.camera_from_face, before.ball_center_camera_mm))
    bound, status = _planar_bound(profile, before, after, steady.impact, center_error_mm)
    return BallMotionReview(chord, steady, _compare(chord.impact, steady.impact), bound, status)
