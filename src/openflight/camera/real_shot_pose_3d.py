"""Camera-space pose and sphere-depth candidates from bound, calibrated observations.

The caller supplies actual observed dots in the order of the measured XYZ
landmarks, and separately observed silhouette-rim pixels, not an IR contour
centroid, predicted marker coordinates, or a pose inferred only from 2D
geometry. These solutions do not certify physical accuracy or contact time.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import cv2 as cv
import numpy as np

from .ball_silhouette_range import BallSilhouettePosition, estimate_ball_position
from .calibrated_rays import calibrated_pixel_rays
from .checkerboard_calibration import CheckerboardCalibration
from .rigid_frame import RigidFrameTransform
from .synthetic_face_landmark_pose import AmbiguousLandmarkPose, estimate_synthetic_face_pose

# pylint: disable=no-member


@dataclass(frozen=True)
class LandmarkPose3D:
    """Point-estimate and reprojection evidence for 3D face-local to camera pose."""

    camera_from_face: RigidFrameTransform
    rms_px: float
    runner_up_rms_px: float | None
    method: str
    physically_validated: bool = False


def _check_points(landmarks, pixels):
    landmarks = np.asarray(landmarks)
    pixels = np.asarray(pixels)
    if landmarks.ndim != 2 or landmarks.shape[1] != 3 or not 4 <= len(landmarks) <= 8:
        raise ValueError("pose requires four to eight bound measured XYZ marker points")
    if pixels.shape != (len(landmarks), 2):
        raise ValueError("each measured XYZ marker requires one observed pixel")
    for points in (landmarks, pixels):
        if points.dtype.kind not in "iuf" or not np.isfinite(points).all():
            raise ValueError("landmark and observed pixel rows must be finite numeric points")
        if len(np.unique(points, axis=0)) != len(points):
            raise ValueError("landmarks and pixel observations must be distinct")
    return landmarks.astype(float), pixels.astype(float)


def _svd(points):
    _, spread, basis = np.linalg.svd(points - points.mean(axis=0), full_matrices=False)
    if spread[1] <= max(1e-9, spread[0] * 1e-3):
        raise ValueError("landmarks lack two-dimensional spatial spread")
    return spread, basis


def _front_visible(pose, xyz):
    normal_dot_origin = pose.rotation[:, 2] @ pose.translation_mm
    nearest_depth = np.min(pose.apply(xyz)[:, 2])
    return normal_dot_origin < 0 < nearest_depth


def _planar(calibration, xyz, pixels, normal, limits):
    if normal[2] < 0:
        normal = -normal
    if normal[2] <= 0.1:
        raise ValueError("planar landmarks do not establish the face's outward direction")
    first = np.array([1., 0, 0]) - normal[0] * normal
    first /= np.linalg.norm(first)
    axes = np.column_stack((first, np.cross(normal, first), normal))
    origin = xyz.mean(axis=0)
    face_to_plane = RigidFrameTransform(axes.T, -axes.T @ origin)
    local = face_to_plane.apply(xyz)
    estimated = estimate_synthetic_face_pose(
        calibration, local[:, :2], pixels, **limits,
    )
    pose = estimated.pose_model_to_camera
    camera_from_face = RigidFrameTransform(
        pose.rotation_model_to_world, pose.translation_model_to_world_mm,
    ).compose(face_to_plane)
    if not _front_visible(camera_from_face, xyz):
        raise ValueError("pose not visible from the calibrated camera")
    return LandmarkPose3D(
        camera_from_face, estimated.rms_px, estimated.runner_up_rms_px, "planar_ippe",
    )


def _candidate_seeds(xyz, normalized):
    for triple in combinations(range(len(xyz)), 3):
        vectors = xyz[list(triple)]
        a, b = vectors[1:] - vectors[0]
        if np.linalg.norm(np.cross(a, b)) <= 1e-3 * max(a @ a, b @ b):
            continue
        fourth = min(set(range(len(xyz))) - set(triple))
        selection = [*triple, fourth]
        try:
            count, rotations, translations, _ = cv.solvePnPGeneric(
                xyz[selection], normalized[selection], np.eye(3), None, flags=cv.SOLVEPNP_AP3P,
            )
        except cv.error:
            continue
        if count:
            yield from zip(rotations, translations)


def _score(calibration, xyz, pixels, seed):
    if not all(np.isfinite(vector).all() for vector in seed):
        return None
    intrinsic, distortion = calibration.camera_matrix, calibration.distortion
    try:
        # Refine every seed on all observed labels, including the held-out fourth.
        rvec, tvec = cv.solvePnPRefineLM(xyz, pixels, intrinsic, distortion, *seed)
        rotation, _ = cv.Rodrigues(rvec)
        pose = RigidFrameTransform(rotation, tvec.reshape(3))
        if not _front_visible(pose, xyz):
            return None
        projected, _ = cv.projectPoints(xyz, rvec, tvec, intrinsic, distortion)
    except (cv.error, ValueError):
        return None
    residual = float(np.sqrt(np.mean(np.sum((projected.reshape(-1, 2) - pixels)**2, axis=1))))
    return (residual, pose) if np.isfinite(residual) else None


def _same_pose(a, b):
    return (
        np.linalg.norm(a.translation_mm - b.translation_mm) < .1
        and np.linalg.norm(a.rotation - b.rotation) < .0025
    )


def _orientation_leverage(calibration, pose, xyz):
    # Translation can mask part of the image motion from a physical rotation.
    # Remove that component and examine the least-visible rotation direction.
    camera_xyz = pose.apply(xyz)
    zero = np.zeros(3)
    _, jacobian = cv.projectPoints(
        camera_xyz, zero, zero, calibration.camera_matrix, calibration.distortion,
    )
    angular, linear = jacobian[:, :3], jacobian[:, 3:6]
    observable = angular - linear @ np.linalg.lstsq(linear, angular, rcond=None)[0]
    sensitivity = np.linalg.svd(observable, compute_uv=False)[-1] / np.sqrt(len(xyz))
    return float(np.deg2rad(10) * sensitivity)



def _nonplanar(calibration, xyz, pixels, rays, limits):
    normalized = rays[:, :2] / rays[:, 2, None]
    candidates = []
    for seed in _candidate_seeds(xyz, normalized):
        score = _score(calibration, xyz, pixels, seed)
        if score is not None:
            candidates.append(score)
    unique = []
    for rms, pose in sorted(candidates, key=lambda item: item[0]):
        if not any(_same_pose(pose, existing) for _, existing in unique):
            unique.append((rms, pose))
    if not unique or unique[0][0] > limits["max_rms_px"]:
        raise ValueError("no nonplanar pose satisfies the reprojection limit")
    best_rms, best_pose = unique[0]
    runner_up = unique[1][0] if len(unique) > 1 else None
    if runner_up is not None and runner_up - best_rms < limits["min_margin_px"]:
        raise AmbiguousLandmarkPose("ambiguous nonplanar face pose", best_rms)
    leverage = _orientation_leverage(calibration, best_pose, xyz)
    if not np.isfinite(leverage) or leverage < limits["min_margin_px"]:
        raise AmbiguousLandmarkPose(
            "ambiguous nonplanar orientation: weak local image leverage", best_rms,
        )
    return LandmarkPose3D(best_pose, best_rms, runner_up, "nonplanar_ap3p_lm")


def solve_bound_landmark_pose(  # pylint: disable=too-many-arguments
    calibration: CheckerboardCalibration,
    landmarks_xyz_mm,
    landmark_pixels_px,
    *,
    image_size: tuple[int, int],
    max_rms_px: float,
    min_margin_px: float,
) -> LandmarkPose3D:
    """Recover calibrated pose from at least four already-bound observed marker identities."""
    if not isinstance(calibration, CheckerboardCalibration):
        raise ValueError("bound pose requires camera calibration")
    if not all(
        isinstance(value, (int, float, np.integer, np.floating))
        and not isinstance(value, (bool, np.bool_)) and np.isfinite(value) and value > 0
        for value in (max_rms_px, min_margin_px)
    ):
        raise ValueError("positive reprojection and ambiguity limits are required")
    xyz, pixels = _check_points(landmarks_xyz_mm, landmark_pixels_px)
    rays = calibrated_pixel_rays(calibration, pixels, image_size=image_size)
    _svd(pixels)
    spread, basis = _svd(xyz)
    limits = {"image_size": image_size, "max_rms_px": max_rms_px, "min_margin_px": min_margin_px}
    if spread[2] <= max(1e-10, spread[0] * 1e-10):
        return _planar(calibration, xyz, pixels, basis[2], limits)
    if spread[2] <= spread[0] * 1e-3:
        raise ValueError("measured depth variation is too small to constrain nonplanar pose")
    return _nonplanar(calibration, xyz, pixels, rays, limits)


def estimate_bound_ball_position(  # pylint: disable=too-many-arguments
    calibration: CheckerboardCalibration,
    rim_pixels_px,
    *,
    image_size: tuple[int, int],
    radius_mm: float,
    max_residual_rad: float,
) -> BallSilhouettePosition:
    """Use a measured sphere radius and corroborated optical silhouette-rim pixels."""
    if not isinstance(calibration, CheckerboardCalibration):
        raise ValueError("ball range requires camera calibration")
    rays = calibrated_pixel_rays(calibration, rim_pixels_px, image_size=image_size)
    return estimate_ball_position(rays, radius_mm=radius_mm, max_residual_rad=max_residual_rad)
