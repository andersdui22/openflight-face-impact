"""Install-space resting-ball reconstruction. Rim size is diagnostic, not a stereo input."""

from dataclasses import dataclass, field
from itertools import combinations
from math import acos, asin, degrees, isfinite
from re import fullmatch
from typing import Literal

import cv2 as cv
import numpy as np

from .calibrated_rays import calibrated_pixel_rays
from .rigid_frame import RigidFrameTransform
from .static_camera_pair_review import StaticCameraOptics, StaticCameraPairReview

BALL_DIAMETER_MM = 42.67
BALL_RADIUS_MM = BALL_DIAMETER_MM / 2


@dataclass(frozen=True)
class InstallationCamera:
    """A fixed optical binding mapped into a common mat frame (+Z above the mat)."""

    optics: StaticCameraOptics
    mat_from_camera: RigidFrameTransform
    world_error_budget_mm: float


@dataclass(frozen=True)
class StationaryCenterView:
    """Full-raster centre and measured image sensitivity from immutable frames."""

    binding: tuple[str, str, str]
    center_projection_px: tuple[float, float]
    center_error_px: float
    original_hashes: tuple[str, ...]
    resting_evidence: bool
    apparent_diameter_px: float | None = None


@dataclass(frozen=True)
class StationaryReviewLimits:
    """Engineering gates for experimental reconstruction, not physical accuracy."""

    min_parallax_deg: float
    max_cross_view_mm: float
    max_total_spread_mm: float
    mat_error_budget_mm: float


@dataclass(frozen=True)
class MultiviewStationaryBall:
    """Static-only candidate; never modifies the official impact or history path."""

    center_mat_mm: tuple[float, float, float]
    unconstrained_center_mat_mm: tuple[float, float, float] | None
    source_bindings: tuple[tuple[str, str, str], ...]
    source_hashes: tuple[tuple[str, ...], ...]
    diagnostic_diameter_px: tuple[tuple[float | None, float], ...]
    camera_center_projections_px: tuple[tuple[float, float], ...]
    geometry_spread_mm: float
    parallax_deg: float | None
    radius_mm: float = field(init=False, default=BALL_RADIUS_MM)
    exposure_sync_verified: Literal[False] = field(init=False, default=False)
    physically_validated: Literal[False] = field(init=False, default=False)
    eligible_for_live_impact: Literal[False] = field(init=False, default=False)


def _positive(v):
    return not isinstance(v, bool) and isinstance(v, (int, float)) and isfinite(v) and v > 0


def add_reviewed_secondary_camera(primary, secondary_optics, reviewed, *, world_error_budget_mm):
    """Reuse the existing checked pair fit; never infer mat coordinates from board fit alone."""
    main = primary.optics
    a = main.camera_id, main.mode_id, main.calibration_revision
    b = secondary_optics.camera_id, secondary_optics.mode_id, secondary_optics.calibration_revision
    if (not isinstance(reviewed, StaticCameraPairReview) or reviewed.primary_binding != a
            or reviewed.secondary_binding != b or a[0] == b[0]
            or len(reviewed.fit) < 3 or len(reviewed.held_out) < 2):
        raise ValueError("Require the exact independently checked existing camera pair and optical revisions")
    if not _positive(world_error_budget_mm):
        raise ValueError("Secondary installation error budget is missing")
    return InstallationCamera(
        secondary_optics, primary.mat_from_camera.compose(reviewed.secondary_from_primary.inverse()),
        world_error_budget_mm,
    )


def _transport(view, camera, height):
    bind = camera.optics.camera_id, camera.optics.mode_id, camera.optics.calibration_revision
    if bind != view.binding or any(not isinstance(s, str) or not s.strip() for s in bind):
        raise ValueError("Stationary view must match its exact physical camera, mode and optics revision")
    if view.resting_evidence is not True:
        raise ValueError("Each observation requires independent evidence of an unmoved ball on the mat")
    if (len(view.original_hashes) < 3 or len(set(view.original_hashes)) != len(view.original_hashes)
            or not all(isinstance(s, str) and fullmatch("[a-f0-9]{64}", s) for s in view.original_hashes)):
        raise ValueError("Provide at least three distinct original frame receipts per view")
    if (not _positive(camera.world_error_budget_mm) or not _positive(view.center_error_px)
            or (view.apparent_diameter_px is not None and not _positive(view.apparent_diameter_px))):
        raise ValueError("Per-view optics and pixel uncertainties require finite positive values")
    eps = view.center_error_px
    pixels = np.asarray(view.center_projection_px, dtype=float)
    if pixels.shape != (2,):
        raise ValueError("Provide a full-raster X/Y image centre")
    delta = np.array([(0, 0), (-eps, -eps), (-eps, eps), (eps, -eps), (eps, eps)])
    cal = camera.optics.optics
    rays_camera = calibrated_pixel_rays(cal, pixels + delta, image_size=cal.image_size)
    pose = camera.mat_from_camera
    origin = pose.translation_mm
    if origin[2] <= height:
        raise ValueError("Ball-center plane must lie below every calibrated camera")
    rays = rays_camera @ pose.rotation.T
    if np.any(rays[:, 2] >= -.1):
        raise ValueError("A viewing ray is grazing or points away from the mat")
    ranges = (height - origin[2]) / rays[:, 2]
    points = origin + ranges[:, None] * rays
    base = points[0]
    spread = float(np.max(np.linalg.norm(points[1:] - base, axis=1)))
    uncertainty = spread + camera.world_error_budget_mm
    return origin, rays[0], base, uncertainty, float(np.linalg.norm(rays[0, :2]) / -rays[0, 2])


def _solve_center(origins, directions, min_parallax_deg):
    angles = [degrees(acos(np.clip(abs(u @ v), 0., 1.))) for u, v in combinations(directions, 2)]
    best = max(angles)
    if best < min_parallax_deg:
        raise ValueError("Views do not supply independent angular parallax")
    projection = np.eye(3)[None, :, :] - np.einsum("ni,nj->nij", directions, directions)
    center, _, rank, _ = np.linalg.lstsq(projection.reshape(-1, 3),
                                         np.einsum("nij,nj->ni", projection, origins).ravel(), rcond=None)
    if rank != 3 or np.any(np.sum((center - origins) * directions, axis=1) <= 0):
        raise ValueError("An unconstrained stereo center is not in front of every camera")
    gaps = np.linalg.norm(np.einsum("nij,nj->ni", projection, center - origins), axis=1)
    return center, best, float(np.max(gaps))


def project_installation_center(point_mat_mm, camera):
    """Project a point in the shared installation frame to native camera pixels."""
    cam = camera.mat_from_camera.inverse().apply(np.array([point_mat_mm]))[0]
    if cam[2] <= BALL_RADIUS_MM:
        raise ValueError("Shared ball cannot lie behind an optical plane")
    lens = camera.optics.optics
    v = np.zeros(3)
    pixel = cv.projectPoints(cam.reshape(1, 3), v, v, lens.camera_matrix, lens.distortion)[0]
    return tuple(map(float, pixel[0, 0]))


def _diameter_px(point, camera):
    cam = camera.mat_from_camera.inverse().apply(np.array([point]))[0]
    axis = cam / np.linalg.norm(cam)
    # Use the actual tangent cone and full camera distortion, not pixel-radius scaling.
    basis = np.eye(3)[np.argmin(np.abs(axis))]
    x = np.cross(axis, basis)
    x /= np.linalg.norm(x)
    angle = asin(BALL_RADIUS_MM / np.linalg.norm(cam))
    phase = np.linspace(0, 2 * np.pi, 96)[:, None]
    rays = np.cos(angle) * axis + np.sin(angle) * (np.cos(phase) * x + np.sin(phase) * np.cross(axis, x))
    lens = camera.optics.optics
    v = np.zeros(3)
    uv = cv.projectPoints(rays, v, v, lens.camera_matrix, lens.distortion)[0].reshape(-1, 2)
    return float(np.mean(np.ptp(uv, axis=0)))


def review_stationary_installation_ball(
    cameras_and_views, *, fixed_installation_reviewed, same_unmoved_ball_confirmed,
    safe_mat_xyxy_mm, limits: StationaryReviewLimits,
):
    """Fuse static rays using known ball radius plus a separately reviewed mat.

    Never uses contour diameter to set physical size or primary depth. An
    ELP-only projection remains supported, but labeled as single-view and not
    eligible for live impact. Same-stationary-ball evidence allows unsynced
    inputs; independent exposure pairing of moving objects is not performed.
    """
    if fixed_installation_reviewed is not True or same_unmoved_ball_confirmed is not True:
        raise ValueError("Independently confirm the fixed installation and same stationary supported ball")
    pairs = tuple(cameras_and_views)
    if not 1 <= len(pairs) <= 8:
        raise ValueError("Supply one to eight independently reviewed cameras")
    if (not all(_positive(v) for v in (limits.min_parallax_deg, limits.max_cross_view_mm,
                                      limits.max_total_spread_mm, limits.mat_error_budget_mm))
            or limits.min_parallax_deg >= 90):
        raise ValueError("Provide positive explicit geometry/uncertainty limits")
    if len({v.binding[0] for _, v in pairs}) != len(pairs):
        raise ValueError("Use no more than one view from each physical camera")
    originals = [h for _, v in pairs for h in v.original_hashes]
    if len(set(originals)) != len(originals):
        raise ValueError("Images reused across camera streams cannot provide parallax")
    box = np.asarray(safe_mat_xyxy_mm, dtype=float)
    if box.shape != (4,) or not np.isfinite(box).all() or np.any(box[2:] <= box[:2]):
        raise ValueError("Provide an independently reviewed rectangular mat support area")
    transport = [_transport(v, c, BALL_RADIUS_MM) for c, v in pairs]
    origins, directions, points = (np.array([item[i] for item in transport]) for i in range(3))
    budget = np.array([item[3] + item[4] * limits.mat_error_budget_mm for item in transport])
    if len(pairs) > 1:
        stereo, parallax, gap = _solve_center(origins, directions, limits.min_parallax_deg)
    else:
        stereo, parallax, gap = None, None, 0.
    # All documented views independently support the same shared center; no
    # cherry-picked subset can hide an incompatible secondary observation.
    center = np.average(points, weights=1 / budget**2, axis=0)
    center[2] = BALL_RADIUS_MM
    pair_spread = max((np.linalg.norm(a - b) for a, b in combinations(points, 2)), default=0.)
    offset = np.linalg.norm(center - stereo) if stereo is not None else 0.
    if max(pair_spread, offset, gap) > limits.max_cross_view_mm:
        raise ValueError("Independent viewing rays and the raised mat plane do not agree")
    guard = max(float(np.max(np.linalg.norm(points - center, axis=1) + budget)), offset, gap,
                limits.mat_error_budget_mm)
    if guard > limits.max_total_spread_mm:
        raise ValueError("Pixel, board or installation uncertainty cannot support a bounded candidate")
    if (np.any(center[:2] - guard - BALL_RADIUS_MM < box[:2])
            or np.any(center[:2] + guard + BALL_RADIUS_MM > box[2:])):
        raise ValueError("Ball and its uncertainty must fit inside the reviewed mat support area")
    return MultiviewStationaryBall(
        tuple(map(float, center)), tuple(map(float, stereo)) if stereo is not None else None,
        tuple(v.binding for _, v in pairs), tuple(v.original_hashes for _, v in pairs),
        tuple((v.apparent_diameter_px, _diameter_px(center, c)) for c, v in pairs),
        tuple(project_installation_center(center, c) for c, _ in pairs), float(guard), parallax,
    )
