"""Compare a reviewed optical ball centre with a separately calibrated mat constraint."""

from dataclasses import dataclass, field
from math import isfinite, radians, sin
from typing import Literal

import numpy as np

from .ground_impact import _basis, _vector
from .recorded_ground_address_ball import GroundAddressBallReview

# pylint: disable=protected-access

_MIN_NORMAL_COMPONENT = sin(radians(10))


@dataclass(frozen=True)
class MatSupportedBallReview:
    """A conditional range comparison; neither centre replaces the other."""

    optical_center_mm: tuple[float, float, float]
    mat_constrained_center_mm: tuple[float, float, float]
    range_disagreement_mm: float
    ray_normal_component: float
    frame_sha256: tuple[str, ...]
    optics_sha256: str
    mat_frame_sha256: str
    physically_validated: Literal[False] = field(init=False, default=False)


def compare_mat_supported_ball(review, *, resting_on_reviewed_mat, max_disagreement_mm):
    """Check the optical ray against the centre-height plane for a ball on the mat.

    Remains a separate hypothesis. The caller must independently verify a
    resting, unteed ball on that same reviewed plane and supply an engineering
    limit for disagreement. This does not infer a mat plane or physical error.
    """
    if not isinstance(review, GroundAddressBallReview):
        raise ValueError("Provide the original optical ball and mat reference review")
    if resting_on_reviewed_mat is not True:
        raise ValueError("Confirm that the ball rested on the reviewed mat, not on a tee")
    radius = review.measured_ball_radius_mm
    if not all(
        isinstance(value, (int, float))
        and not isinstance(value, bool) and isfinite(value) and value > 0
        for value in (radius, max_disagreement_mm)
    ):
        raise ValueError("Provide a measured radius and a positive independent disagreement limit")
    ref = review.reference
    normal, _ = _basis(ref)
    origin = _vector(ref.plane_origin_mm)
    optical = _vector(ref.stationary_ball_center_mm)
    optical_range = float(np.linalg.norm(optical))
    camera_height = -float(origin @ normal)
    if optical[2] <= 0 or camera_height <= radius or not isfinite(optical_range):
        raise ValueError("The reviewed ball and mat must be in front of the camera")
    ray = optical / optical_range
    component = -float(ray @ normal)
    if component < _MIN_NORMAL_COMPONENT:
        raise ValueError("The optical ray is too oblique to constrain the centre height")
    distance = (camera_height - radius) / component
    disagreement = abs(distance - optical_range)
    if not isfinite(disagreement) or disagreement > max_disagreement_mm:
        raise ValueError("The optical centre and mat-supported hypothesis disagree")
    return MatSupportedBallReview(
        tuple(map(float, optical)),
        tuple(map(float, distance * ray)),
        disagreement, component, review.frame_sha256,
        review.optics_candidate_file_sha256, review.board_frame_sha256,
    )
