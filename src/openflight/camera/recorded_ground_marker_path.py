"""Offline modeled ground path from independently bound image marker annotations."""

from dataclasses import dataclass

import cv2 as cv
import numpy as np

from .ground_departure_order import GroundDepartureOrder
from .ground_impact import GroundAnalysis, GroundReference
from .ground_replay_evidence import GroundFrameOrigin, GroundReplayPose, analyze_ground_replay
from .real_shot_live_metric_profile import canonical_face_coordinates, prepare_live_metric_profile
from .real_shot_pose_3d import solve_bound_landmark_pose
from .recorded_ground_departure import review_ground_departure_order
from .recorded_ground_window import read_ground_original_window


@dataclass(frozen=True)
class GroundPathGeometry:
    """Independent camera-frame plane/ball and face-local measured sole with club optics."""

    club_profile: dict
    metric_setup: dict
    reference: GroundReference
    sole_xyz_face_mm: np.ndarray
    expected_calibration_revision: str | None = None


@dataclass(frozen=True)
class BoundGroundMarker:
    """An explicitly identified image point; weak and estimated points never fit the pose."""

    identity: str
    xy_px: tuple[float, float]
    evidence: str


@dataclass(frozen=True)
class GroundMarkerFrame:
    """Annotations and the independently supplied original image identity."""

    origin: GroundFrameOrigin
    markers: tuple[BoundGroundMarker, ...]


@dataclass(frozen=True)
class GroundPoseReview:
    """Image evidence count and fit decision for one original frame."""

    frame_index: int
    status: str
    strong_observation_count: int
    reprojection_rms_px: float | None = None


@dataclass(frozen=True)
class GroundMarkerPathReport:
    """Conditional outcomes and the fit diagnostics needed to explain abstention."""

    analysis: GroundAnalysis
    pose_frames: tuple[GroundPoseReview, ...]
    calibration_revision: str
    physically_validated: bool = False
    sensor_timing_verified: bool = False
    departure_order: GroundDepartureOrder | None = None


def _fit_allowed_pose(profile, observed):
    landmarks = dict(zip(profile.marker_ids, profile.marker_xyz_mm, strict=True))
    return solve_bound_landmark_pose(
        profile.calibration,
        canonical_face_coordinates(
            [landmarks[row.identity] for row in observed], profile.face_handedness,
        ),
        [row.xy_px for row in observed],
        image_size=profile.calibration.image_size,
        max_rms_px=1.5,
        min_margin_px=0.1,
    )


def _review_pose(profile, origin, annotated):
    frame_index = origin.frame_index
    if annotated.origin != origin:
        return None, GroundPoseReview(frame_index, "origin_mismatch", 0)
    if origin.duplicate_of_index is not None:
        return None, GroundPoseReview(frame_index, "repeated_frame", 0)
    markers = annotated.markers
    ids = {row.identity for row in markers}
    valid_labels = ("observed", "weak_observed", "estimated")
    if (len(ids) != len(markers) or not ids.issubset(profile.marker_ids)
            or any(row.evidence not in valid_labels for row in markers)):
        return None, GroundPoseReview(frame_index, "invalid_marker_evidence", 0)
    observed = [row for row in markers if row.evidence == "observed"]
    count = len(observed)
    if count < 4:
        return None, GroundPoseReview(frame_index, "less_than_four_strong_observations", count)
    try:
        pose = _fit_allowed_pose(profile, observed)
    except (ValueError, cv.error, np.linalg.LinAlgError):  # pylint: disable=no-member
        return None, GroundPoseReview(frame_index, "pose_not_supported", count)
    review = GroundPoseReview(frame_index, "supported_model_pose", count, pose.rms_px)
    return pose.camera_from_face, review


def review_recorded_ground_marker_path(stream, manifest, bracket, *, geometry, annotations):
    """Fit camera-from-face poses against exact frames before using the existing ground model."""
    profile = prepare_live_metric_profile(manifest, geometry.club_profile, geometry.metric_setup)
    expected = geometry.expected_calibration_revision
    if expected is not None and profile.revision != expected:
        raise ValueError("The club calibration changed after the ground inputs were reviewed")
    if not isinstance(bracket, (list, tuple)) or len(bracket) != 2:
        raise ValueError("Supply the inclusive original frame window")
    origins = read_ground_original_window(stream, manifest, *bracket)
    if len(annotations) != len(origins):
        raise ValueError("Supply exactly one marker evidence row per original frame")
    poses, reviews = [], []
    for origin, annotated in zip(origins, annotations, strict=True):
        pose, review = _review_pose(profile, origin, annotated)
        reviews.append(review)
        poses.append(GroundReplayPose(annotated.origin, pose))
    # The reference/profile inputs are anatomical. The fitted pose maps a
    # right-handed solver basis; transform the sole through the same X rule.
    sole = geometry.sole_xyz_face_mm
    if profile.face_handedness == "right" and isinstance(sole, np.ndarray) and (
        sole.ndim == 2 and sole.shape[1] == 3 and sole.dtype.kind in "iuf"
    ):
        sole = canonical_face_coordinates(sole, profile.face_handedness)
    analysis = analyze_ground_replay(geometry.reference, sole, origins, tuple(poses))
    order = review_ground_departure_order(stream, manifest, origins, analysis.first_contact)
    return GroundMarkerPathReport(analysis, tuple(reviews), profile.revision, departure_order=order)
