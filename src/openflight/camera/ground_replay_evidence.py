"""Bind a ground/sole model to qualified poses from an original replay window."""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from .ground_impact import (
    GroundAnalysis,
    GroundObservation,
    GroundReference,
    SolePoseSample,
    analyze_ground_and_low_point,
)
from .rigid_frame import RigidFrameTransform

_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class GroundFrameOrigin:
    """Original manifest index and delivery sequence with verified content identities.

    Supply the luminance hash over the decoded unmodified luma plane. Supply
    duplicate provenance for both identities checked across the recording,
    not just the selected window. None means a checked original, not unknown.
    """

    recording_id: str
    frame_index: int
    delivery_sequence: int
    payload_sha256: str
    luminance_sha256: str
    duplicate_of_index: int | None


@dataclass(frozen=True)
class GroundReplayPose:
    """Independently qualified metric pose bound to its original image.

    Use None when a pose is absent, ambiguous, or depends on predicted marker
    positions. The pose is itself a model of measured observations, not truth.
    """

    origin: GroundFrameOrigin
    ground_from_club: RigidFrameTransform | None


def _index(value: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _valid_origin(frame: GroundFrameOrigin) -> bool:
    return (
        isinstance(frame.recording_id, str)
        and bool(frame.recording_id.strip())
        and _index(frame.frame_index)
        and _index(frame.delivery_sequence)
        and all(
            isinstance(digest, str) and _SHA256.fullmatch(digest)
            for digest in (frame.payload_sha256, frame.luminance_sha256)
        )
    )


def _window_issue(origins: tuple[GroundFrameOrigin, ...]) -> str | None:
    if not all(_valid_origin(frame) for frame in origins):
        return "invalid_original_frame_basis"
    if len({frame.recording_id for frame in origins}) != 1:
        return "mixed_recording_evidence"
    if any(right.frame_index != left.frame_index + 1 for left, right in zip(origins, origins[1:])):
        return "noncontiguous_original_frames"
    if any(
        right.delivery_sequence != left.delivery_sequence + 1
        for left, right in zip(origins, origins[1:])
    ):
        return "nonconsecutive_delivery_evidence"
    if (
        any(frame.duplicate_of_index is not None for frame in origins)
        or len({frame.payload_sha256 for frame in origins}) != len(origins)
        or len({frame.luminance_sha256 for frame in origins}) != len(origins)
    ):
        return "repeated_frame_evidence"
    return None


def _withheld(reason: str) -> GroundAnalysis:
    unknown = GroundObservation("withheld", reason)
    return GroundAnalysis(unknown, unknown)


def analyze_ground_replay(
    reference: GroundReference | None,
    sole_vertices_mm: np.ndarray | None,
    original_window: tuple[GroundFrameOrigin, ...],
    poses: tuple[GroundReplayPose, ...],
) -> GroundAnalysis:
    """Check original-to-pose correspondence, then reuse the model solver.

    Original windows come from verified recording evidence, not from pose
    outputs. Verify raw bytes, decode luma and establish metric pose/reference
    validity before calling this pure adapter. Unique hashes and consecutive
    delivery are necessary here, but do not establish independent exposures.
    No clock, frame rate or exposure time is inferred. GroundObservation's
    contact fraction is spatial interpolation along a chord, not a time fraction.
    Both quantities remain mathematical model outcomes, not physical measurements.
    """
    if len(original_window) < 2:
        return _withheld("missing_original_frame_bracket")
    issue = _window_issue(original_window)
    if issue is not None:
        return _withheld(issue)
    if len(poses) != len(original_window):
        return _withheld("missing_or_extra_replay_poses")
    if any(pose.origin != origin for pose, origin in zip(poses, original_window)):
        return _withheld("pose_original_frame_mismatch")
    if any(not isinstance(pose.ground_from_club, RigidFrameTransform) for pose in poses):
        return _withheld("missing_or_unqualified_replay_pose")

    return analyze_ground_and_low_point(
        reference,
        sole_vertices_mm,
        tuple(SolePoseSample(pose.origin.frame_index, pose.ground_from_club) for pose in poses),
    )
