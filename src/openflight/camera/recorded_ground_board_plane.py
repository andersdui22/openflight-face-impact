"""Estimate a camera-space plane from a reviewed board lying on the hitting surface."""

from dataclasses import dataclass
from hashlib import sha256

import cv2 as cv
import numpy as np

from .real_shot_board_annotation import assist_recording_board_annotation
from .real_shot_multiview_calibration import _recording_candidate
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
