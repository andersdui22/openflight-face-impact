"""Estimate a camera-space plane from a reviewed board lying on the hitting surface."""

from dataclasses import dataclass, field
from hashlib import sha256
from math import degrees
from typing import Literal

import cv2 as cv
import numpy as np

from .continuous_recording import read_payload
from .real_shot_board_annotation import assist_recording_board_annotation
from .real_shot_multiview_calibration import _recording_candidate
from .recording_observations import decode_recorded_luma
from .synthetic_face_landmark_pose import estimate_synthetic_face_pose

# pylint: disable=protected-access,no-member


@dataclass(frozen=True)
class GroundBoardPlaneReview:
    """Conditional plane and target line; does not establish a stationary ball or contact."""

    recording_id: str
    frame_index: int
    frame_sha256: str
    optics_candidate_file_sha256: str
    image_orientation_choice: int
    origin_camera_mm: tuple[float, float, float]
    outward_normal_camera: tuple[float, float, float]
    target_forward_camera: tuple[float, float, float]
    fit_rms_px: float
    held_out_rms_px: float
    held_out_max_px: float
    board_surface_offset_mm: float
    physically_validated: bool = False


def _fit_board_optical_plane(board, calibration, pixels):
    objects = np.asarray(board.object_points(), dtype=float)
    columns = np.arange(len(objects)) % board.columns
    rows = np.arange(len(objects)) // board.columns
    fit = (columns + rows) % 2 == 0
    if sum(fit) < 6 or sum(~fit) < 6:
        raise ValueError("Use a checkerboard with at least twelve inner corners")
    flags = {"image_size": calibration.image_size, "max_rms_px": 1.0, "min_margin_px": 0.1}
    fitted = estimate_synthetic_face_pose(calibration, objects[fit, :2], pixels[fit], **flags)
    pose = fitted.pose_model_to_camera
    projected = cv.projectPoints(
        objects[~fit], cv.Rodrigues(pose.rotation_model_to_world)[0],
        pose.translation_model_to_world_mm, calibration.camera_matrix, calibration.distortion,
    )[0].reshape(-1, 2)
    errors = np.linalg.norm(projected - pixels[~fit], axis=1)
    if not np.isfinite(errors).all() or errors.max() > 1.0:
        raise ValueError("Held-out board corners disagree with the camera-space plane")
    return fitted, float(np.sqrt(np.mean(errors**2))), float(errors.max())


def review_recorded_ground_board_plane(stream, manifest, data):
    """Use a confirmed board orientation, surface offset and verified original image only."""
    if manifest.get("state") != "complete":
        raise ValueError("Ground board review needs a completed original recording")
    if data.get("surface_and_target_confirmed") is not True:
        raise ValueError("Confirm the board lies flat on the hitting surface and +X points forward")
    gap = data.get("board_surface_offset_mm")
    if (
        not isinstance(gap, (int, float)) or isinstance(gap, bool)
        or not np.isfinite(gap) or gap < 0
    ):
        raise ValueError("Supply the measured offset from the hitting surface to the printed plane")
    optics = data.get("optics_candidate_json")
    board, calibration = _recording_candidate(optics, manifest)
    found = assist_recording_board_annotation(stream, manifest, data)
    if data.get("frame_sha256") != found["frame_sha256"]:
        raise ValueError("Board orientation evidence must match the verified original frame hash")
    choice = data.get("orientation_choice")
    choices = found["board_choices"]
    if not isinstance(choice, int) or isinstance(choice, bool) or not 0 <= choice < len(choices):
        raise ValueError("Select the physically confirmed board orientation")
    pixels = np.asarray(choices[choice]["board_pixels_px"])
    fitted, held_out_rms, held_out_max = _fit_board_optical_plane(board, calibration, pixels)
    pose = fitted.pose_model_to_camera
    outward = pose.rotation_model_to_world[:, 2]
    plane_origin = pose.translation_model_to_world_mm - gap * outward
    return GroundBoardPlaneReview(
        manifest["id"], found["index"], found["frame_sha256"], sha256(optics.encode()).hexdigest(),
        choice, tuple(map(float, plane_origin)), tuple(map(float, outward)),
        tuple(map(float, pose.rotation_model_to_world[:, 0])),
        fitted.rms_px, held_out_rms, held_out_max, float(gap),
    )


@dataclass(frozen=True)
class GroundBoardRepeatability:
    """Observed fit repeatability under shared optics, not calibrated error bounds."""

    recording_id: str
    frame_indexes: tuple[int, int, int]
    payload_sha256: tuple[str, str, str]
    optics_candidate_file_sha256: str
    max_target_change_deg: float
    max_normal_change_deg: float
    max_plane_shift_mm: float
    max_held_out_error_px: float
    physically_validated: Literal[False] = field(init=False, default=False)


_RADIUS_FRAMES = 8
_MAX_BOARD_DRIFT_PX = 2.0
_MIN_ORIENTATION_GAP_PX = 1.0


def _review_luma(stream, mode, frame, interior):
    raster = decode_recorded_luma(read_payload(stream, frame), mode)
    return sha256(raster[interior].tobytes()).hexdigest()


def _same_reference_axes(corners, options):
    scores = sorted(
        (float(np.linalg.norm(np.asarray(option["board_pixels_px"]) - corners, axis=1).max()), idx)
        for idx, option in enumerate(options)
    )
    if not scores or scores[0][0] > _MAX_BOARD_DRIFT_PX:
        raise ValueError("The board reference moved in the check frames")
    if len(scores) >= 2 and scores[1][0] - scores[0][0] < _MIN_ORIENTATION_GAP_PX:
        raise ValueError("The check frame does not establish a unique matching board orientation")
    return options[scores[0][1]]["board_pixels_px"]


def _check_static_views(stream, manifest, data, primary, corners):
    entry = next(frame for frame in manifest["frames"] if frame["index"] == primary.frame_index)
    mode = manifest["mode"]
    mask = np.zeros((mode["height"], mode["width"]), np.uint8)
    cv.fillConvexPoly(mask, cv.convexHull(np.rint(corners).astype(np.int32)), 1)
    interior = mask.astype(bool)
    unique = {_review_luma(stream, mode, entry, interior)}
    frames = sorted(
        (row for row in manifest["frames"]
         if 0 < abs(row["index"] - primary.frame_index) <= _RADIUS_FRAMES),
        key=lambda row: (abs(row["index"] - primary.frame_index), row["index"]),
    )
    witnesses = []
    for frame in frames:
        signature = _review_luma(stream, mode, frame, interior)
        if signature in unique:
            continue
        try:
            detected = assist_recording_board_annotation(
                stream, manifest, {**data, "index": frame["index"]},
            )
        except ValueError as error:
            if str(error) != "No complete checkerboard in the chosen frame":
                raise
            continue
        matched = _same_reference_axes(corners, detected["board_choices"])
        witnesses.append((frame, matched))
        unique.add(signature)
    if len(witnesses) < 2:
        raise ValueError("The board needs two independent original check frames")
    return witnesses[:2]


def _direction_angle(first, other):
    return degrees(np.arctan2(np.linalg.norm(np.cross(first, other)), np.dot(first, other)))


def _repeatability_metrics(board, calibration, primary, witnesses):
    anchor = np.asarray(primary.origin_camera_mm)
    target_changes, normal_changes, plane_shifts, held_out = [], [], [], []
    for _, pixels in witnesses:
        fitted, _, error = _fit_board_optical_plane(board, calibration, np.asarray(pixels))
        pose = fitted.pose_model_to_camera
        normal = pose.rotation_model_to_world[:, 2]
        target = pose.rotation_model_to_world[:, 0]
        origin = pose.translation_model_to_world_mm - primary.board_surface_offset_mm * normal
        target_changes.append(_direction_angle(primary.target_forward_camera, target))
        normal_changes.append(_direction_angle(primary.outward_normal_camera, normal))
        plane_shifts.append(abs(float(normal @ (anchor - origin))))
        held_out.append(error)
    return max(target_changes), max(normal_changes), max(plane_shifts), max(held_out)


def review_ground_board_repeatability(stream, manifest, data):
    """Check that the previously identified board axes repeat on separate originals."""
    if data.get("reference_unchanged_confirmed") is not True:
        raise ValueError("Confirm that the camera, board and physical target remained unchanged")
    primary = review_recorded_ground_board_plane(stream, manifest, data)
    detection = assist_recording_board_annotation(stream, manifest, data)
    primary_choice = detection["board_choices"][primary.image_orientation_choice]
    corners = np.asarray(primary_choice["board_pixels_px"])
    witnesses = _check_static_views(stream, manifest, data, primary, corners)
    board, calibration = _recording_candidate(data["optics_candidate_json"], manifest)
    return GroundBoardRepeatability(
        primary.recording_id, (primary.frame_index, *(frame["index"] for frame, _ in witnesses)),
        (primary.frame_sha256, *(frame["sha256"] for frame, _ in witnesses)),
        primary.optics_candidate_file_sha256,
        *_repeatability_metrics(board, calibration, primary, witnesses),
    )
