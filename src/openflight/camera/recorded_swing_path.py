"""Opt-in conditional Swing Path review of qualified original replay evidence."""

from dataclasses import dataclass
from math import isfinite

from .contact_swing_path import PathReference, PathReview, PathSample, review_contact_swing_path
from .ground_replay_evidence import (
    GroundFrameOrigin,
    GroundReplayPose,
    _valid_origin,
    _window_issue,
)
from .recorded_ground_departure import ground_ball_departure_sources
from .recorded_ground_window import read_ground_original_window
from .rigid_frame import RigidFrameTransform

# pylint: disable=protected-access


@dataclass(frozen=True)
class ReplayPathBounds:
    """Externally established face-origin position bounds, not reprojection error.

    Values must be positive finite XYZ-distance bounds for these specific
    poses and metric frame, in millimetres. This module checks binding, not
    the independent real-world procedure that produced a bound.
    """

    pose_calibration_revision: str
    reference_revision: str
    original_frames: tuple[GroundFrameOrigin, ...]
    face_origin_error_mm: tuple[float, ...]


def _inconclusive(reason):
    return PathReview("inconclusive", reason)


def _frame_slice(original_window, departure_sources):
    if (not isinstance(departure_sources, tuple) or len(departure_sources) != 2
            or not all(isinstance(item, GroundFrameOrigin) and _valid_origin(item)
                       for item in departure_sources)):
        return None
    a, b = departure_sources
    by_index = {origin.frame_index: origin for origin in original_window}
    if (b.frame_index != a.frame_index + 1
            or any(by_index.get(origin.frame_index) != origin for origin in departure_sources)):
        return None
    return tuple(by_index.get(i) for i in range(a.frame_index - 1, b.frame_index + 2))


def _position_bounds(bounds, reference, revision, selected):
    if (
        not isinstance(revision, str) or not revision
        or bounds.pose_calibration_revision != revision
        or bounds.reference_revision != reference.revision or bounds.original_frames != selected
    ):
        return "replay_position_bound_mismatch"
    values = bounds.face_origin_error_mm
    if not isinstance(values, tuple) or len(values) != 4 or any(
        not isinstance(value, (int, float)) or isinstance(value, bool)
        or not isfinite(value) or value <= 0 for value in values
    ):
        return "invalid_independent_replay_position_bounds"
    return None


def _select_original_inputs(original_window, departure_sources):
    if not all(isinstance(origin, GroundFrameOrigin) for origin in original_window):
        return None, "invalid_original_frame_basis"
    issue = _window_issue(original_window)
    if issue is not None:
        return None, issue
    selected = _frame_slice(original_window, departure_sources)
    if selected is None:
        return None, "need_bound_observed_ball_departure"
    if any(item is None for item in selected):
        return None, "need_contiguous_around_departure"
    return selected, None


def review_replay_swing_path(  # pylint: disable=too-many-arguments
    *, reference, original_window, poses, departure_sources, pose_calibration_revision, bounds
):
    """Adapt observed-marker poses and independent error bounds to the path solver.

    No endpoint 3D error is derived from image-fit RMS. The departure sources
    must independently be verified from original stationary and outgoing ball
    evidence. The fixed landmark is the calibrated face origin, not a dot
    that disappears or the changing extremity of the club.
    """
    if not isinstance(reference, PathReference):
        return _inconclusive("need_calibrated_target_and_player_hand")
    if not isinstance(bounds, ReplayPathBounds):
        return _inconclusive("missing_independent_replay_position_bounds")
    selected, reason = _select_original_inputs(original_window, departure_sources)
    if reason is not None:
        return _inconclusive(reason)
    issue = _position_bounds(bounds, reference, pose_calibration_revision, selected)
    if issue is not None:
        return _inconclusive(issue)
    return _review_poses(reference, selected, poses, bounds.face_origin_error_mm)


def _review_poses(reference, selected, poses, errors):
    if not all(isinstance(pose, GroundReplayPose) for pose in poses):
        return _inconclusive("need_observed_replay_poses")
    by_index = {row.origin.frame_index: row for row in poses}
    if len(by_index) != len(poses):
        return _inconclusive("need_observed_replay_poses")
    samples = []
    for origin, error in zip(selected, errors, strict=True):
        pose = by_index.get(origin.frame_index)
        if pose is None or pose.origin != origin or not isinstance(
            pose.ground_from_club, RigidFrameTransform,
        ):
            return _inconclusive("need_observed_replay_poses")
        samples.append(PathSample(
            origin.frame_index, origin.payload_sha256, reference.revision,
            tuple(map(float, pose.ground_from_club.translation_mm)), error, True,
        ))
    return review_contact_swing_path(
        reference, tuple(samples), (selected[1].frame_index, selected[2].frame_index),
    )


def review_recorded_swing_path(stream, manifest, bracket, **inputs):
    """Recheck original bytes and optical departure before a conditional review."""
    if not isinstance(inputs.get("bounds"), ReplayPathBounds):
        return _inconclusive("missing_independent_replay_position_bounds")
    original_window = read_ground_original_window(stream, manifest, *bracket)
    departure_sources = ground_ball_departure_sources(stream, manifest, original_window)
    return review_replay_swing_path(
        **inputs, original_window=original_window, departure_sources=departure_sources,
    )
