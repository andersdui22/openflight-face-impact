"""Model a stationary ball only when distinct original images support the same range."""

from dataclasses import dataclass
from hashlib import sha256

import numpy as np

from .continuous_recording import read_payload
from .ground_impact import GroundReference
from .real_shot_live_optical import live_optical_rim
from .real_shot_multiview_calibration import _recording_candidate
from .real_shot_pose_3d import estimate_bound_ball_position
from .recorded_ground_board_plane import GroundBoardPlaneReview
from .recording_observations import decode_recorded_luma

# pylint: disable=protected-access


@dataclass(frozen=True)
class GroundBallReviewInputs:
    """Independent stationary region, measured sphere and engineering disagreement limits."""

    optics_candidate_json: str
    frame_indexes: tuple[int, ...]
    frame_sha256: tuple[str, ...]
    center_hint_xy_px: tuple[float, float]
    stationary_radius_hint_px: float
    measured_ball_radius_mm: float
    max_center_disagreement_mm: float
    max_plane_penetration_mm: float
    near_ball_mm: float
    stationary_ball_confirmed: bool
    unchanged_fixed_camera_confirmed: bool


@dataclass(frozen=True)
class GroundAddressBallReview:
    """Conditional reference, not a sensor event or physically validated measurement."""

    reference: GroundReference
    recording_id: str
    frame_indexes: tuple[int, ...]
    frame_sha256: tuple[str, ...]
    optics_candidate_file_sha256: str
    board_recording_id: str
    board_frame_sha256: str
    measured_ball_radius_mm: float
    center_disagreement_mm: float
    ball_height_above_plane_mm: float
    max_angular_residual_rad: float
    physically_validated: bool = False


def _positive(value, *, allow_zero=False):
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool)
        and np.isfinite(value) and (value >= 0 if allow_zero else value > 0)
    )


def _inputs(manifest, plane, data):
    if (manifest.get("state") != "complete"
            or not isinstance(plane, GroundBoardPlaneReview)
            or not isinstance(data.optics_candidate_json, str)):
        raise ValueError("Use a completed original recording and a reviewed board plane")
    if (
        data.stationary_ball_confirmed is not True
        or data.unchanged_fixed_camera_confirmed is not True
    ):
        raise ValueError("Confirm the stationary ball and unchanged fixed camera")
    digest = sha256(data.optics_candidate_json.encode()).hexdigest()
    if plane.optics_candidate_file_sha256 != digest:
        raise ValueError("The address ball must use the exact same optics as the board plane")
    limits = (data.stationary_radius_hint_px, data.measured_ball_radius_mm,
              data.max_center_disagreement_mm)
    nonnegative = (data.near_ball_mm, data.max_plane_penetration_mm)
    if (
        not all(map(_positive, limits))
        or not all(_positive(v, allow_zero=True) for v in nonnegative)
    ):
        raise ValueError("Supply the measured ball radius and finite positive review limits")
    coordinates = data.center_hint_xy_px
    if len(coordinates) != 2 or not all(_positive(v, allow_zero=True) for v in coordinates):
        raise ValueError("Select the ball search region in original pixels")


def _address_entries(manifest, data, plane):
    indexes, hashes = data.frame_indexes, data.frame_sha256
    if (not 3 <= len(indexes) <= 8 or not all(
        isinstance(index, int) and not isinstance(index, bool) and index >= 0 for index in indexes
    ) or tuple(sorted(set(indexes))) != indexes or len(set(hashes)) != len(indexes)):
        raise ValueError("Choose three to eight distinct original stationary-ball frames in order")
    entries = {item["index"]: item for item in manifest["frames"]}
    selected = [entries.get(index) for index in indexes]
    if (
        any(item is None for item in selected)
        or tuple(item["sha256"] for item in selected) != hashes
    ):
        raise ValueError("Stationary-ball frame hashes must match the original recording")
    if any(item["sha256"] == plane.frame_sha256 for item in selected):
        raise ValueError("Use stationary-ball images separate from the board pose image")
    return selected


def _ball_models(stream, mode, entries, calibration, data):
    x, y = data.center_hint_xy_px
    half = int(np.ceil(1.65 * data.stationary_radius_hint_px)) + 2
    cx, cy = round(x), round(y)
    seen, estimates = set(), []
    for item in entries:
        image = decode_recorded_luma(read_payload(stream, item), mode)
        rim = live_optical_rim(image, {"x": x, "y": y}, data.stationary_radius_hint_px)
        crop = image[cy - half:cy + half + 1, cx - half:cx + half + 1]
        digest = sha256(crop.tobytes()).digest()
        if digest in seen:
            raise ValueError("Stationary-ball neighborhoods repeat the same luminance")
        seen.add(digest)
        estimates.append(estimate_bound_ball_position(
            calibration, rim.samples_xy_px, image_size=calibration.image_size,
            radius_mm=data.measured_ball_radius_mm, max_residual_rad=0.003,
        ))
    return estimates


def review_recorded_ground_address_ball(stream, manifest, plane, data):
    """Fit original raw optical rims without assuming the ball rests on the plane."""
    _inputs(manifest, plane, data)
    entries = _address_entries(manifest, data, plane)
    _, calibration = _recording_candidate(data.optics_candidate_json, manifest)
    estimates = _ball_models(stream, manifest["mode"], entries, calibration, data)
    positions = np.asarray([model.center_camera_mm for model in estimates])
    disagreement = float(np.linalg.norm(positions[:, None] - positions, axis=2).max())
    if disagreement > data.max_center_disagreement_mm:
        raise ValueError("The original images disagree on the stationary optical ball centre")
    ball = positions.mean(axis=0)
    origin = np.asarray(plane.origin_camera_mm)
    outward = np.asarray(plane.outward_normal_camera)
    height = float((ball - origin) @ outward)
    if not np.isfinite(height) or height <= 0 or (
        height + data.max_plane_penetration_mm < data.measured_ball_radius_mm
    ):
        raise ValueError("The fitted sphere conflicts with the independently reviewed ground plane")
    return GroundAddressBallReview(
        GroundReference(origin, outward, np.asarray(plane.target_forward_camera),
                        ball, data.near_ball_mm),
        manifest["id"], data.frame_indexes, data.frame_sha256,
        plane.optics_candidate_file_sha256, plane.recording_id, plane.frame_sha256,
        data.measured_ball_radius_mm, disagreement, height,
        max(model.max_residual_rad for model in estimates),
    )
