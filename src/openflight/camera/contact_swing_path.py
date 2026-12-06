"""Review local club motion from observed metric 3D points in a calibrated frame."""

from dataclasses import dataclass, field
from math import asin, atan2, degrees, hypot, isfinite, radians, sin
from typing import Literal

import numpy as np

from .ground_impact import GroundReference, _basis

Classification = Literal["in_to_out", "out_to_in", "neutral", "inconclusive"]
# Initial software review band, not a physical acceptance criterion.
NEUTRAL_DEGREES = 3.0
MIN_HOP_MM = 5.0


@dataclass(frozen=True)
class PathSample:
    """One qualified, independently observed pose's same physical landmark."""

    frame_index: int
    payload_sha256: str
    frame_revision: str
    landmark_mm: tuple[float, float, float]
    xyz_error_mm: float
    observed: bool


@dataclass(frozen=True)
class PathReview:
    """Qualitative geometric result, not a precise angle or measured exposure."""

    classification: Classification
    reason: str | None
    around_departure: tuple[int, int] | None = None
    physically_validated: Literal[False] = field(init=False, default=False)


@dataclass(frozen=True)
class PathReference:
    """Reviewed target and independent normal bound in one metric revision.

    The direction bound must already include the effect of this same normal
    bound on the target vector, not just endpoint position error.
    """

    ground: GroundReference
    revision: str
    hand: Literal["left", "right"]
    direction_error_deg: float
    normal_error_deg: float | None = None


def _check_path_samples(reference, samples, departure):
    if (
        len(departure) != 2 or departure[1] != departure[0] + 1
        or departure[0] < 1 or len(samples) != 4
    ):
        return "need_resolved_adjacent_departure_and_neighbor_frames"
    if tuple(s.frame_index for s in samples) != tuple(range(departure[0] - 1, departure[1] + 2)):
        return "need_contiguous_around_departure"
    if len({s.payload_sha256 for s in samples}) != len(samples):
        return "repeat_payloads_cannot_corroborate_motion"
    if any(
        not s.observed or s.frame_revision != reference.revision
        or not isfinite(s.xyz_error_mm) or s.xyz_error_mm < 0
        or len(s.payload_sha256) != 64 or set(s.payload_sha256) - set("0123456789abcdef")
        for s in samples
    ):
        return "need_observed_poses_with_bounded_error_in_same_metric_frame"
    return None


def _local_direction(delta, forward, outward, motion_error_mm, target_error_deg):
    along = float(delta @ forward)
    across = float(delta @ outward)
    separation = hypot(along, across)
    if not isfinite(motion_error_mm) or along <= max(MIN_HOP_MM, motion_error_mm):
        return "inconclusive"
    boundary = degrees(asin(motion_error_mm / separation)) + target_error_deg
    direction = degrees(atan2(across, along))
    low, high = direction - boundary, direction + boundary
    if low <= -90.0 or high >= 90.0:
        return "inconclusive"
    if low > NEUTRAL_DEGREES:
        return "in_to_out"
    if high < -NEUTRAL_DEGREES:
        return "out_to_in"
    if low >= -NEUTRAL_DEGREES and high <= NEUTRAL_DEGREES:
        return "neutral"
    return "inconclusive"


def _reference_issue(reference):
    if reference is None or reference.hand not in ("left", "right") or not reference.revision:
        return "need_calibrated_target_and_player_hand"
    target_error = reference.direction_error_deg
    if not isfinite(target_error) or not 0 <= target_error < 45:
        return "target_direction_uncertainty_unknown"
    normal_error = reference.normal_error_deg
    if (not isinstance(normal_error, (float, int)) or isinstance(normal_error, bool)
            or not isfinite(normal_error) or not 0 < normal_error < 90):
        return "ground_normal_uncertainty_unknown"
    return None


def review_contact_swing_path(
    reference: PathReference | None,
    samples: tuple[PathSample, ...],
    departure: tuple[int, int],
) -> PathReview:
    """Require agreement of approach, bracket and exit displacements, no timing.

    Project observed 3D displacement vectors onto the ground orientation, not
    the pixels of a raised head onto a ground-plane homography. Right-handed
    outward is to the target line's right; a left-handed player's is opposite.
    The samples must be four adjacent, distinct observations of the same
    fixed club landmark. Payload hashes identify inputs, not sensor timing.
    """
    reason = _reference_issue(reference) or _check_path_samples(reference, samples, departure)
    if reason:
        return PathReview("inconclusive", reason)
    try:
        normal, forward = _basis(reference.ground)
    except ValueError:
        return PathReview("inconclusive", "invalid_calibrated_ground_basis")
    positions = np.asarray([sample.landmark_mm for sample in samples])
    if (positions.shape != (4, 3) or positions.dtype.kind not in "iuf"
            or not np.isfinite(positions).all()):
        return PathReview("inconclusive", "invalid_observed_metric_landmark")
    toward_left = np.cross(normal, forward)
    outward = toward_left if reference.hand == "left" else -toward_left
    # Projector difference has spectral norm sin(beta); the perturbed
    # projector is a contraction on the separate endpoint error.
    normal_term = sin(radians(reference.normal_error_deg))
    directions = [
        _local_direction(
            delta, forward, outward,
            a.xyz_error_mm + b.xyz_error_mm + normal_term * hypot(*delta),
            reference.direction_error_deg,
        )
        for delta, a, b in zip(np.diff(positions, axis=0), samples[:-1], samples[1:], strict=True)
    ]
    if len(set(directions)) != 1 or directions[0] == "inconclusive":
        return PathReview(
            "inconclusive", "local_segments_disagree_or_overlap_neutral_zone", departure,
        )
    return PathReview(directions[0], None, departure)
