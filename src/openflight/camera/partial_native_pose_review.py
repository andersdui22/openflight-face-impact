"""A conditional pose interpolation check for one partially observed native frame."""

from dataclasses import dataclass, field
from hashlib import sha256
from typing import Literal

import cv2 as cv
import numpy as np

from .real_shot_contact_geometry import _interpolated_rigid
from .real_shot_live_metric import (
    _fit_marker_pose,
    _native_delivery_sequence,
    _strong_marker_indexes,
    _strong_marker_inputs,
)
from .real_shot_live_metric_profile import canonical_face_coordinates
from .real_shot_marker_profile import GEOMETRIC_REACQUISITION
from .real_shot_pose_3d import _front_visible
from .rigid_frame import RigidFrameTransform

# pylint: disable=protected-access,no-member

_SAMPLES = 101
_MAX_REPROJECTION_PX = 1.5
_MAX_SAMPLE_SPAN = 0.18


@dataclass(frozen=True)
class PartialNativePoseReview:
    """The model's pose at a constrained path phase, not a sensor observation."""

    frame_indexes: tuple[int, int, int]
    delivery_sequences: tuple[int, int, int]
    original_luma_sha256: tuple[str, str, str]
    observed_middle_ids: tuple[str, str, str]
    interpolated_pose: RigidFrameTransform
    phase_fraction: float
    phase_sample_span: tuple[float, float]
    leave_one_out_errors_px: tuple[float, float, float]
    sensor_contact_time_known: Literal[False] = field(init=False, default=False)
    physically_validated: Literal[False] = field(init=False, default=False)


def _verified_frames(observations, marker_views, image_size):
    if len(observations) != 3 or len(marker_views) != 3:
        raise ValueError("Provide the three adjacent original frames with matched marker views")
    indexes = tuple(row[0] for row in observations)
    if (
        any(not isinstance(index, int) or isinstance(index, bool) or index < 0 for index in indexes)
        or indexes != tuple(range(indexes[0], indexes[0] + 3))
        or indexes != tuple(row["index"] for row in marker_views)
    ):
        raise ValueError("Marker views must identify the three adjacent original frames")
    if any(row[2] for row in observations):
        raise ValueError("Review requires distinct original luminance frames")
    frames = tuple(row[1] for row in observations)
    if any(
        not isinstance(frame.image, np.ndarray)
        or frame.image.dtype != np.uint8
        or frame.image.shape != image_size[::-1]
        for frame in frames
    ):
        raise ValueError("Original luminance must match the calibrated camera image size")
    sequences = tuple(_native_delivery_sequence(frame) for frame in frames)
    if sequences != tuple(range(sequences[0], sequences[0] + 3)):
        raise ValueError("Review requires consecutive native deliveries")
    digests = tuple(sha256(frame.image.tobytes()).hexdigest() for frame in frames)
    if len(set(digests)) != 3:
        raise ValueError("Review requires distinct original luminance frames")
    if any(row.get("candidate_policy") == GEOMETRIC_REACQUISITION for row in marker_views):
        raise ValueError("Geometric reacquisition does not establish pose continuity")
    return indexes, sequences, digests


def _middle_markers(profile, middle):
    indexes = _strong_marker_indexes(profile, middle)
    if len(indexes) != 3:
        raise ValueError("This review needs exactly three strong observed dots in the middle frame")
    model = canonical_face_coordinates(
        [profile.marker_xyz_mm[index] for index in indexes], profile.face_handedness,
    )
    pixels = np.asarray([middle["positions_px"][index] for index in indexes], dtype=float)
    if (
        pixels.shape != (3, 2)
        or not np.isfinite(pixels).all()
        or np.any(pixels < 0)
        or np.any(pixels >= profile.calibration.image_size)
        or np.linalg.svd(pixels - pixels.mean(axis=0), compute_uv=False)[-1] < 1.0
    ):
        raise ValueError("The three dots must be distinct, noncollinear and inside the image")
    return tuple(profile.marker_ids[index] for index in indexes), model, pixels


def _projection_errors(calibration, model, pixels, path):
    xyz = np.stack([pose.apply(model) for _, pose in path])
    valid = np.array([_front_visible(pose, model) for _, pose in path])
    zero = np.zeros(3)
    predicted, _ = cv.projectPoints(
        xyz.reshape(-1, 3), zero, zero, calibration.camera_matrix, calibration.distortion,
    )
    errors = np.linalg.norm(predicted.reshape(-1, 3, 2) - pixels, axis=-1)
    errors[~valid] = np.inf
    return errors


def _fit_sample(errors):
    accepted = np.flatnonzero(np.max(errors, axis=1) <= _MAX_REPROJECTION_PX)
    if accepted.size == 0:
        raise ValueError("The observed dots do not support the endpoint pose path")
    start, end = int(accepted[0]), int(accepted[-1])
    if (
        start == 0 or end == _SAMPLES - 1
        or end - start + 1 != len(accepted)
        or (end - start) / (_SAMPLES - 1) > _MAX_SAMPLE_SPAN
    ):
        raise ValueError("The observed dots do not uniquely constrain an interior pose phase")
    best = int(accepted[np.argmin(np.sum(errors[accepted] ** 2, axis=1))])
    return best, start, end


def review_partial_native_pose(profile, observations, marker_views):
    """Test a constrained model, never substitute it for a live contact endpoint.

    Each pair of observed middle dots predicts the third along the same
    shortest-rotation, linear-translation chord. Phase is fitted from pixels;
    neither delivery index nor nominal rate is treated as exposure time.
    """
    indexes, sequences, digests = _verified_frames(
        observations, marker_views, profile.calibration.image_size,
    )
    labels, model, middle = _middle_markers(profile, marker_views[1])
    try:
        first, last = (
            _fit_marker_pose(profile, *_strong_marker_inputs(profile, view)).camera_from_face
            for view in (marker_views[0], marker_views[2])
        )
        path = list(_interpolated_rigid(first, last, np.linspace(0, 1, _SAMPLES)))
        errors = _projection_errors(profile.calibration, model, middle, path)
        best, start, end = _fit_sample(errors)
        held_out = []
        for held in range(3):
            selected, _, _ = _fit_sample(np.delete(errors, held, axis=1))
            held_out.append(float(errors[selected, held]))
            if held_out[-1] > _MAX_REPROJECTION_PX:
                raise ValueError("The held-out observed dot disagrees with the pose phase")
    except (cv.error, np.linalg.LinAlgError) as error:
        raise ValueError("The interpolated pose could not be resolved") from error
    return PartialNativePoseReview(
        indexes, sequences, digests, labels, path[best][1], float(path[best][0]),
        (float(path[start][0]), float(path[end][0])), tuple(held_out),
    )
