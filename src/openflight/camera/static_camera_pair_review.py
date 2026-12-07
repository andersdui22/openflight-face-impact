"""Review a fixed camera pair using a shared, static checkerboard.

Inputs are reviewed image observations bound to each camera's own calibration.
A passing result is geometry evidence only, not a sensor-clock or impact result.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from re import fullmatch

import numpy as np
from scipy.optimize import least_squares

from .calibrated_rays import calibrated_pixel_rays
from .checkerboard_calibration import Checkerboard, CheckerboardCalibration
from .real_shot_multiview_calibration import _board_pose, _Evidence, _rms_projection
from .rigid_frame import RigidFrameTransform

_MAX_BOARD_RMS_PX = .6
_MAX_CROSS_CAMERA_RMS_PX = .75
_MIN_FIT_NORMAL_SPAN_DEG = 10
_MAX_PAIRS = 16


@dataclass(frozen=True)
class StaticCameraOptics:
    """Independent lens calibration and its camera/mode/revision binding."""

    camera_id: str
    mode_id: str
    calibration_revision: str
    optics: CheckerboardCalibration


@dataclass(frozen=True)
class StaticBoardImage:
    """Source-frame evidence; caretaking and source digest are caller attestations."""

    camera_id: str
    mode_id: str
    calibration_revision: str
    image_size: tuple[int, int]
    frame_sha256: str
    ordered_corners_px: np.ndarray
    original_luma_sha256: str | None = None


@dataclass(frozen=True)
class StaticBoardPair:
    """The same marked board corner starts both orders, with no board motion."""

    pose_id: str
    primary: StaticBoardImage
    secondary: StaticBoardImage
    same_static_board_and_order_confirmed: bool


@dataclass(frozen=True)
class StaticBoardPairScore:
    """Cross-projection errors by destination camera, using the other view's pose."""

    pose_id: str
    primary_frame_sha256: str
    secondary_frame_sha256: str
    primary_rms_px: float
    secondary_rms_px: float


@dataclass(frozen=True)
class StaticPairFitSensitivity:
    """Observed variation between static model fits, not a physical error bound."""

    status: str
    attempted: int = 0
    supported: int = 0
    unresolved_pair_ids: tuple[str, ...] = ()
    max_secondary_center_delta_mm: float | None = None
    max_relative_rotation_delta_deg: float | None = None


@dataclass(frozen=True)
class StaticPairHoldoutSensitivity:
    """Passes of supported fit-only alternatives on the unchanged independent pairs."""

    checked_subsets: int
    passing_subsets: int
    failing_omission_ids: tuple[str, ...]


@dataclass(frozen=True)
class StaticCameraPairReview:
    """Maps primary optical coordinates into secondary optical coordinates."""

    primary_binding: tuple[str, str, str]
    secondary_binding: tuple[str, str, str]
    board: Checkerboard
    secondary_from_primary: RigidFrameTransform
    fit: tuple[StaticBoardPairScore, ...]
    held_out: tuple[StaticBoardPairScore, ...]
    physically_validated: bool = False
    exposure_sync_verified: bool = False
    eligible_for_live_impact: bool = False
    fit_sensitivity: StaticPairFitSensitivity | None = None
    holdout_sensitivity: StaticPairHoldoutSensitivity | None = None


@dataclass(frozen=True)
class _View:
    pixels: np.ndarray
    pose: RigidFrameTransform


@dataclass(frozen=True)
class _PairedView:
    source: StaticBoardPair
    primary: _View
    secondary: _View


def _binding(camera):
    fields = camera.camera_id, camera.mode_id, camera.calibration_revision
    if any(not isinstance(value, str) or not value.strip() for value in fields):
        raise ValueError("camera, mode and optics revision must be present")
    return fields


def _image(cv, board, objects, source, camera, *, seen):  # pylint: disable=too-many-arguments
    if _binding(source) != _binding(camera):
        raise ValueError("view does not match the selected camera, mode and optics revision")
    digest = source.frame_sha256
    if not isinstance(digest, str) or not fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("view requires the original frame SHA-256")
    pixels = np.asarray(source.ordered_corners_px)
    if pixels.shape != (len(objects), 2) or len(np.unique(pixels, axis=0)) != len(objects):
        raise ValueError("view requires all distinct, consistently ordered board corners")
    calibrated_pixel_rays(camera.optics, pixels, image_size=source.image_size)
    pixels = np.ascontiguousarray(pixels, dtype=np.float64)
    # Corner order defines the board axes, not a new optical observation.
    order = np.lexsort((pixels[:, 1], pixels[:, 0]))
    corner_key = (source.camera_id, (pixels[order] + 0.).tobytes())
    keys = [digest, corner_key]
    luma = source.original_luma_sha256
    if luma is not None:
        if not isinstance(luma, str) or not fullmatch(r"[a-f0-9]{64}", luma):
            raise ValueError("view requires a valid original luminance SHA-256")
        keys.append((source.camera_id, "luma", luma))
    if any(key in seen for key in keys):
        raise ValueError("frame or corner evidence is reused across pairs")
    seen.update(keys)
    evidence = _Evidence(camera.optics, board, _MAX_BOARD_RMS_PX, _MAX_CROSS_CAMERA_RMS_PX, 5.)
    return _View(pixels, _board_pose(cv, objects, pixels, evidence)[0])


def _register(cv, board, objects, pairs, cameras):
    seen = set()
    for pair in pairs:
        if not isinstance(pair.pose_id, str) or not pair.pose_id.strip() or pair.pose_id in seen:
            raise ValueError("static board pose IDs must be unique and nonempty")
        if pair.same_static_board_and_order_confirmed is not True:
            raise ValueError(
                "confirm a stationary board and matching marked corner order for each pair"
            )
        seen.add(pair.pose_id)
        yield _PairedView(
            pair,
            _image(cv, board, objects, pair.primary, cameras[0], seen=seen),
            _image(cv, board, objects, pair.secondary, cameras[1], seen=seen),
        )


def _initial_fit(fit):
    normals = np.array([pair.primary.pose.rotation[:, 2] for pair in fit])
    span = np.degrees(np.arccos(np.clip(normals @ normals.T, -1, 1))).max()
    if span < _MIN_FIT_NORMAL_SPAN_DEG:
        raise ValueError("fit requires more variation in stationary checkerboard orientations")
    guesses = [pair.secondary.pose.compose(pair.primary.pose.inverse()) for pair in fit]
    u, _, vt = np.linalg.svd(np.sum([row.rotation for row in guesses], axis=0))
    rotation = u @ np.diag([1., 1., np.linalg.det(u @ vt)]) @ vt
    return RigidFrameTransform(rotation, np.median([row.translation_mm for row in guesses], axis=0))


def _projection(cv, pose, optics):
    return (cv.Rodrigues(pose.rotation)[0], pose.translation_mm), (
        optics.camera_matrix, optics.distortion,
    )


def _refine(cv, objects, fit, optics):
    def encode(pose):
        return np.r_[cv.Rodrigues(pose.rotation)[0].ravel(), pose.translation_mm]

    def decode(values):
        return RigidFrameTransform(cv.Rodrigues(values[:3])[0], values[3:])

    def residual(parameters):
        offset, *positions = parameters.reshape(-1, 6)
        transform = decode(offset)
        errors = []
        for six, pair in zip(positions, fit, strict=True):
            board_in_primary = decode(six)
            for view, pose, lens in zip(
                (pair.primary, pair.secondary),
                (board_in_primary, transform.compose(board_in_primary)), optics, strict=True,
            ):
                extrinsics, intrinsics = _projection(cv, pose, lens)
                projected, _ = cv.projectPoints(objects, *extrinsics, *intrinsics)
                errors.append((projected.reshape(-1, 2) - view.pixels).ravel())
        return np.concatenate(errors)

    start = np.concatenate([encode(_initial_fit(fit)), *(encode(row.primary.pose) for row in fit)])
    result = least_squares(residual, start, x_scale="jac", loss="soft_l1", f_scale=.3, max_nfev=100)
    if not result.success or not np.isfinite(result.x).all():
        raise ValueError("joint static board fit did not converge")
    return decode(result.x[:6])


def _scores(cv, objects, transform, optics, views):
    for pair in views:
        guesses = (transform.inverse().compose(pair.secondary.pose),
                   transform.compose(pair.primary.pose))
        errors = []
        observations = pair.primary, pair.secondary
        for guess, lens, observed in zip(guesses, optics, observations, strict=True):
            if np.any(guess.apply(objects)[:, 2] <= 0):
                raise ValueError("cross-projected board has nonpositive depth")
            extrinsics, intrinsics = _projection(cv, guess, lens)
            error = _rms_projection(cv, objects, observed.pixels, extrinsics, intrinsics)
            if not isfinite(error) or error > _MAX_CROSS_CAMERA_RMS_PX:
                raise ValueError(f"cross-camera board RMS exceeds 0.75 px: {pair.source.pose_id}")
            errors.append(error)
        yield StaticBoardPairScore(pair.source.pose_id, pair.source.primary.frame_sha256,
                                   pair.source.secondary.frame_sha256, errors[0], errors[1])


def _fit_subset_sensitivity(cv, objects, fitting, lenses, baseline, *, independent):  # pylint: disable=too-many-arguments
    if not 4 <= len(fitting) <= 6:
        return StaticPairFitSensitivity("needs_four_to_six_fit_pairs"), None
    center = baseline.inverse().translation_mm
    distances, angles, unresolved, check_failures = [], [], [], []
    for index, pair in enumerate(fitting):
        subset = (*fitting[:index], *fitting[index + 1:])
        try:
            alternative = _refine(cv, objects, subset, lenses)
            tuple(_scores(cv, objects, alternative, lenses, subset))
        except (ValueError, cv.error, np.linalg.LinAlgError):
            unresolved.append(pair.source.pose_id)
            continue
        distances.append(float(np.linalg.norm(alternative.inverse().translation_mm - center)))
        cosine = (np.trace(baseline.rotation.T @ alternative.rotation) - 1.) / 2.
        angles.append(float(np.degrees(np.arccos(np.clip(cosine, -1., 1.)))))
        # The alternative is already fixed. Test it independently without
        # selecting a different transform or moving any check pair into fit.
        try:
            tuple(_scores(cv, objects, alternative, lenses, independent))
        except (ValueError, cv.error, np.linalg.LinAlgError):
            check_failures.append(pair.source.pose_id)
    return (
        StaticPairFitSensitivity(
            "unresolved_subset" if unresolved else "assessed", len(fitting), len(distances),
            tuple(unresolved), max(distances, default=None), max(angles, default=None),
        ),
        StaticPairHoldoutSensitivity(
            len(distances), len(distances) - len(check_failures), tuple(check_failures),
        ),
    )


def review_static_camera_pair(  # pylint: disable=too-many-arguments
    primary: StaticCameraOptics,
    secondary: StaticCameraOptics,
    board: Checkerboard,
    fit: tuple[StaticBoardPair, ...],
    held_out: tuple[StaticBoardPair, ...],
    *,
    measured_pitch_confirmed: bool,
    include_fit_sensitivity: bool = False,
) -> StaticCameraPairReview:
    """Fit on three or more independent static pairs; independently cross-project holdouts."""
    import cv2 as cv  # pylint: disable=import-outside-toplevel,no-member

    cameras = primary, secondary
    bindings = tuple(_binding(camera) for camera in cameras)
    if bindings[0][0] == bindings[1][0]:
        raise ValueError("two distinct physical camera identities are required")
    if not isinstance(include_fit_sensitivity, bool):
        raise ValueError("Fit sensitivity must be explicitly enabled or disabled")
    if measured_pitch_confirmed is not True:
        raise ValueError("confirm board pitch was measured at current print or display scale")
    if len(fit) < 3 or len(held_out) < 2 or len(fit) + len(held_out) > _MAX_PAIRS:
        raise ValueError("use at least three fit and two held-out pairs, at most 16 total")
    if max(board.rows, board.columns) > 24:
        raise ValueError("at most 24 inner corners per axis are supported in this review")
    objects = np.ascontiguousarray(board.object_points(), dtype=np.float64)
    lenses = primary.optics, secondary.optics
    try:
        paired = tuple(_register(cv, board, objects, (*fit, *held_out), cameras))
        fitting, independent = paired[:len(fit)], paired[len(fit):]
        relative = _refine(cv, objects, fitting, lenses)
        fit_scores = tuple(_scores(cv, objects, relative, lenses, fitting))
        held_out_scores = tuple(_scores(cv, objects, relative, lenses, independent))
        fit_check, transfer_check = (
            _fit_subset_sensitivity(cv, objects, fitting, lenses, relative, independent=independent)
            if include_fit_sensitivity else (None, None)
        )
        return StaticCameraPairReview(
            *bindings, board, relative, fit_scores, held_out_scores,
            fit_sensitivity=fit_check, holdout_sensitivity=transfer_check,
        )
    except cv.error as error:  # pylint: disable=no-member
        raise ValueError("OpenCV could not review the static camera pair") from error
