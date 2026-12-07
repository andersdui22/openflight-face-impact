"""Triangulate bound club markers against a rigidly attached metric checkerboard.

The checkerboard must move as one rigid assembly with the club; placing a
board behind a freely moved club does not register its views. Board corner
orientation must be consistent across views, and marker labels must refer
to the same observed physical dots. No face centre, frame, material sag,
bulge/roll radii, or physical measurement accuracy is inferred.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256

import numpy as np

from .calibrated_rays import calibrated_pixel_rays
from .checkerboard_calibration import Checkerboard, CheckerboardCalibration
from .continuous_recording import read_payload
from .real_shot_calibration import _board
from .recording_observations import decode_recorded_luma
from .rigid_frame import RigidFrameTransform


@dataclass(frozen=True)
class RegisteredMarkerView:
    """One view with explicitly ordered board corners and observed marker IDs."""

    view_id: str
    image_size: tuple[int, int]
    board_pixels_px: np.ndarray
    marker_pixels_px: Mapping[str, tuple[float, float]]


@dataclass(frozen=True)
class MarkerCalibrationQuality:
    """Independent diagnostics, not statistical error bounds in millimetres."""

    marker_id: str
    fit_max_error_px: float
    held_out_max_error_px: float
    fit_view_ids: tuple[str, ...]
    held_out_view_ids: tuple[str, ...]
    max_ray_angle_deg: float
    board_depth_response_mm_per_px: float | None = None


@dataclass(frozen=True)
class MultiviewMarkerGeometry:
    """Metric candidate in the board's coordinate system, not the face frame."""

    marker_ids: tuple[str, ...]
    marker_xyz_board_mm: tuple[tuple[float, float, float], ...]
    marker_quality: tuple[MarkerCalibrationQuality, ...]
    board_view_rms_px: tuple[tuple[str, float], ...]
    max_distance_from_fit_plane_mm: float
    physically_validated: bool = False


@dataclass(frozen=True)
class _RegisteredView:
    view_id: str
    camera_from_board: RigidFrameTransform
    board_rms_px: float
    marker_pixels_px: Mapping[str, tuple[float, float]]
    marker_rays_board: Mapping[str, np.ndarray]


RECORDED_MAX_BOARD_RMS_PX = 1.0
RECORDED_MIN_RAY_ANGLE_DEG = 5.0


@dataclass(frozen=True)
class _Evidence:
    calibration: CheckerboardCalibration
    board: Checkerboard
    max_board_rms_px: float
    max_marker_error_px: float
    min_ray_angle_deg: float
    max_reprojection_shift_mm: float | None = None


def _positive_limit(value: float) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def _rms_projection(cv, points, pixels, pose, optics) -> float:
    projected, _ = cv.projectPoints(points, *pose, *optics)
    errors = projected.reshape(-1, 2) - pixels
    return float(np.sqrt(np.mean(np.sum(errors**2, axis=1))))


def _board_pose(cv, objects, pixels, evidence) -> tuple[RigidFrameTransform, float]:
    calibration = evidence.calibration
    optics = calibration.camera_matrix, calibration.distortion
    count, rotations, translations, _ = cv.solvePnPGeneric(
        objects, pixels, *optics, flags=cv.SOLVEPNP_IPPE
    )
    candidates = []
    for rvec, tvec in zip(rotations, translations):
        if not (np.isfinite(rvec).all() and np.isfinite(tvec).all()):
            continue
        rvec, tvec = cv.solvePnPRefineLM(objects, pixels, *optics, rvec, tvec)
        if not (np.isfinite(rvec).all() and np.isfinite(tvec).all()):
            continue
        transform = RigidFrameTransform(cv.Rodrigues(rvec)[0], tvec.reshape(3))
        if np.any(transform.apply(objects)[:, 2] <= 0):
            continue
        rms = _rms_projection(cv, objects, pixels, (rvec, tvec), optics)
        if rms <= evidence.max_board_rms_px:
            candidates.append((rms, transform))
    if not count or not candidates:
        raise ValueError("checkerboard pose exceeds the board RMS limit")
    candidates.sort(key=lambda pair: pair[0])
    score, best = candidates[0]
    for other_score, other in candidates[1:]:
        shares_fit = other_score - score <= evidence.max_board_rms_px / 2
        distinct_normal = np.dot(best.rotation[:, 2], other.rotation[:, 2]) < math.cos(
            math.radians(evidence.min_ray_angle_deg / 2)
        )
        if shares_fit and distinct_normal:
            angle = math.degrees(math.acos(float(np.clip(
                np.dot(best.rotation[:, 2], other.rotation[:, 2]), -1., 1.,
            ))))
            raise ValueError(
                f"checkerboard pose is ambiguous (RMS {score:.3f} vs {other_score:.3f} px; "
                f"board normals {angle:.1f}° apart)"
            )
    return best, score


def _checked_board_pose(cv, objects, corners, evidence, *, view_id):
    """Use the same finite, calibrated image and IPPE checks before and during fitting."""
    try:
        if corners.shape != (len(objects), 2) or len(np.unique(corners, axis=0)) != len(objects):
            raise ValueError("view needs distinct and completely ordered checkerboard corners")
        calibrated_pixel_rays(evidence.calibration, corners, image_size=evidence.calibration.image_size)
        return _board_pose(cv, objects, np.ascontiguousarray(corners, dtype=np.float64), evidence)
    except ValueError as error:
        raise ValueError(f"Frame {view_id}: {error}") from error
    except cv.error as error:
        raise ValueError(f"Frame {view_id}: checkerboard pose could not be solved") from error


def _register_views(cv, views, evidence) -> tuple[_RegisteredView, ...]:
    objects = np.ascontiguousarray(evidence.board.object_points(), dtype=np.float64)
    registered, corner_keys, view_ids = [], set(), set()
    for view in views:
        if (
            not isinstance(view, RegisteredMarkerView)
            or not isinstance(view.view_id, str)
            or not view.view_id.strip()
            or view.view_id in view_ids
        ):
            raise ValueError("view identifiers must be unique and nonempty")
        view_ids.add(view.view_id)
        corners = np.asarray(view.board_pixels_px)
        if view.image_size != evidence.calibration.image_size:
            raise ValueError("checkerboard view image dimensions do not match the calibration")
        pose, rms = _checked_board_pose(cv, objects, corners, evidence, view_id=view.view_id)
        order = np.lexsort((corners[:, 1], corners[:, 0]))
        key = (corners[order] + 0.).tobytes()
        if key in corner_keys:
            raise ValueError("duplicate checkerboard view across fit or held-out splits")
        corner_keys.add(key)
        if not isinstance(view.marker_pixels_px, Mapping) or not view.marker_pixels_px:
            raise ValueError("view needs observed marker pixels by stable ID")
        marker_ids = tuple(view.marker_pixels_px)
        if any(not isinstance(label, str) or not label.strip() for label in marker_ids):
            raise ValueError("marker identifiers must be nonempty strings")
        pixels = np.asarray(list(view.marker_pixels_px.values()))
        if pixels.shape != (len(marker_ids), 2) or len(np.unique(pixels, axis=0)) != len(pixels):
            raise ValueError("view marker observations must have distinct pixel pairs")
        rays = calibrated_pixel_rays(evidence.calibration, pixels, image_size=view.image_size)
        registered.append(_RegisteredView(
            view.view_id, pose, rms,
            dict(zip(marker_ids, map(tuple, pixels))),
            dict(zip(marker_ids, rays @ pose.rotation)),
        ))
    return tuple(registered)


def _ray_intersection(
    marker_id: str, views: Sequence[_RegisteredView], min_ray_angle_deg: float
) -> tuple[np.ndarray, float]:
    origins = np.array([view.camera_from_board.inverse().translation_mm for view in views])
    rays = np.array([view.marker_rays_board[marker_id] for view in views])
    # Acute angle between lines: opposing nearly collinear rays are also degenerate.
    max_angle = math.degrees(math.acos(float(np.clip(np.abs(rays @ rays.T).min(), 0, 1))))
    if max_angle < min_ray_angle_deg:
        raise ValueError(f"{marker_id}: insufficient ray parallax")
    projectors = np.eye(3) - rays[:, :, None] * rays[:, None, :]
    # Minimize summed squared transverse distances from the rays.
    point = np.linalg.solve(projectors.sum(axis=0), np.einsum("nij,nj->i", projectors, origins))
    return point, max_angle


def _pixel_residuals(cv, marker_id, point, views, calibration):
    """Residuals in the actual measured raster of each fixed board pose."""
    zero = np.zeros(3)
    residuals = []
    for view in views:
        camera = view.camera_from_board.apply(point.reshape(1, 3))
        if camera[0, 2] <= 0:
            raise ValueError(f"{marker_id}: triangulation lies behind a camera")
        projected, _ = cv.projectPoints(
            camera, zero, zero, calibration.camera_matrix, calibration.distortion,
        )
        residual = projected.ravel() - view.marker_pixels_px[marker_id]
        if not np.isfinite(residual).all():
            raise ValueError(f"{marker_id}: projection is not finite")
        residuals.append(residual)
    return np.asarray(residuals)


def _max_reprojection(cv, marker_id, point, views, calibration) -> float:
    residuals = _pixel_residuals(cv, marker_id, point, views, calibration)
    return max(float(np.linalg.norm(row)) for row in residuals)


def _refine_fit_reprojection(cv, marker_id, point, fit, evidence):
    from scipy.optimize import least_squares  # pylint: disable=import-outside-toplevel

    limit = evidence.max_reprojection_shift_mm
    for view in fit:
        pose = view.camera_from_board
        depth = pose.apply(point.reshape(1, 3))[0, 2]
        if depth <= limit * np.abs(pose.rotation[2]).sum():
            raise ValueError(f"{marker_id}: refinement box could cross the camera plane")

    def residual(offset):
        return _pixel_residuals(cv, marker_id, point + offset, fit, evidence.calibration).ravel()

    initial = residual(np.zeros(3))
    result = least_squares(
        residual, np.zeros(3), bounds=(-limit, limit), method="trf", max_nfev=32,
    )
    if (not result.success or not np.isfinite(result.x).all() or any(result.active_mask)
            or np.linalg.norm(result.x) >= limit):
        raise ValueError(f"{marker_id}: refinement shift is unresolved or exceeds its bound")
    if result.fun @ result.fun > initial @ initial + 1e-10:
        raise ValueError(f"{marker_id}: refinement did not preserve the training objective")
    return point + result.x


def _board_depth_response(cv, point, fit, calibration) -> float | None:
    """Fixed-pose linearized board Z response to unit stacked pixel error."""
    zero = np.zeros(3)
    blocks = []
    try:
        for view in fit:
            pose = view.camera_from_board
            _, jacobian = cv.projectPoints(
                pose.apply(point.reshape(1, 3)), zero, zero,
                calibration.camera_matrix, calibration.distortion,
            )
            blocks.append(jacobian[:, 3:6] @ pose.rotation)
        design = np.vstack(blocks)
        if not np.isfinite(design).all() or np.linalg.matrix_rank(design) != 3:
            return None
        response = float(np.linalg.norm(np.linalg.pinv(design)[2]))
        return response if math.isfinite(response) else None
    except (cv.error, np.linalg.LinAlgError):
        return None


class _HeldOutProjectionError(ValueError):
    """The fit was retained, but at least one check frame exceeded tolerance."""


def _fit_marker(cv, marker_id, fit, held_out, evidence):
    fit = [view for view in fit if marker_id in view.marker_pixels_px]
    held_out = [view for view in held_out if marker_id in view.marker_pixels_px]
    if len(fit) < 3 or len(held_out) < 2:
        raise ValueError(f"{marker_id}: needs three fit and two held-out observations")
    point, angle = _ray_intersection(marker_id, fit, evidence.min_ray_angle_deg)
    fit_error = _max_reprojection(cv, marker_id, point, fit, evidence.calibration)
    if fit_error > evidence.max_marker_error_px:
        raise ValueError(f"{marker_id}: fit marker projection exceeds its error limit")
    if evidence.max_reprojection_shift_mm is not None:
        point = _refine_fit_reprojection(cv, marker_id, point, fit, evidence)
        fit_error = _max_reprojection(cv, marker_id, point, fit, evidence.calibration)
        if fit_error > evidence.max_marker_error_px:
            raise ValueError(f"{marker_id}: refined fit marker projection exceeds its error limit")
    check_errors = np.linalg.norm(
        _pixel_residuals(cv, marker_id, point, held_out, evidence.calibration), axis=1,
    )
    test_error = float(check_errors.max())
    if test_error > evidence.max_marker_error_px:
        failures = ", ".join(
            f"frame {view.view_id}: {error:.3f} px"
            for view, error in zip(held_out, check_errors, strict=True)
            if error > evidence.max_marker_error_px
        )
        raise _HeldOutProjectionError(
            f"{marker_id}: held-out marker projection exceeds its error limit "
            f"({failures}; limit {evidence.max_marker_error_px:.3f} px)"
        )
    quality = MarkerCalibrationQuality(
        marker_id, fit_error, test_error, tuple(view.view_id for view in fit),
        tuple(view.view_id for view in held_out), angle,
        _board_depth_response(cv, point, fit, evidence.calibration),
    )
    return point, quality


def calibrate_multiview_markers(  # pylint: disable=too-many-arguments
    calibration: CheckerboardCalibration,
    board: Checkerboard,
    fit_views: Sequence[RegisteredMarkerView],
    validation_views: Sequence[RegisteredMarkerView],
    *,
    max_board_rms_px: float,
    max_marker_error_px: float,
    min_ray_angle_deg: float,
    max_reprojection_shift_mm: float | None = None,
) -> MultiviewMarkerGeometry:
    """Fit on three or more independent views and test on at least two others.

    Each marker must meet those counts, but every view need not show every
    marker. Validation view pose uses only the ordered board corners, not
    the held-out marker pixels. Limits are explicit experiment parameters.
    An optional positive reprojection shift budget enables a fit-only
    experiment with fixed board poses. The default recorded workflow is
    unchanged; a fit or held-out gate never relaxes for this candidate.
    """
    import cv2 as cv  # pylint: disable=import-outside-toplevel,no-member

    if not isinstance(calibration, CheckerboardCalibration) or not isinstance(board, Checkerboard):
        raise ValueError("calibrated camera and metric checkerboard are required")
    if len(fit_views) < 3 or len(validation_views) < 2:
        raise ValueError("at least three fit and two held-out views are required")
    if not all(map(_positive_limit, (max_board_rms_px, max_marker_error_px, min_ray_angle_deg))):
        raise ValueError("calibration quality limits must be positive and finite")
    if not 1 <= min_ray_angle_deg <= 45:
        raise ValueError("minimum ray angle must be between 1 and 45 degrees")

    if max_reprojection_shift_mm is not None and not _positive_limit(max_reprojection_shift_mm):
        raise ValueError("the optional reprojection shift must be positive finite millimetres")
    evidence = _Evidence(
        calibration, board, max_board_rms_px, max_marker_error_px, min_ray_angle_deg,
        max_reprojection_shift_mm,
    )
    try:
        views = _register_views(cv, (*fit_views, *validation_views), evidence)
        fit, test = views[:len(fit_views)], views[len(fit_views):]
        marker_ids = tuple(sorted({label for view in views for label in view.marker_pixels_px}))
        if len(marker_ids) not in (4, 5):
            raise ValueError("calibration requires exactly four or five distinct marker IDs")
        fit_results, check_failures = [], []
        for label in marker_ids:
            try:
                fit_results.append(_fit_marker(cv, label, fit, test, evidence))
            except _HeldOutProjectionError as error:
                check_failures.append(str(error))
        if check_failures:
            raise ValueError("; ".join(check_failures))
        points, quality = zip(*fit_results)
        xyz = np.asarray(points)
        centred = xyz - xyz.mean(axis=0)
        _, scales, axes = np.linalg.svd(centred, full_matrices=False)
    except cv.error as error:  # pylint: disable=no-member
        raise ValueError("calibration geometry could not be solved") from error

    if scales[0] <= 0 or scales[1] < scales[0] * 0.02:
        raise ValueError("marker geometry is collinear or too narrow")
    if any(
        np.linalg.norm(point - earlier) <= scales[0] * 1e-4
        for index, point in enumerate(xyz) for earlier in xyz[:index]
    ):
        raise ValueError("marker geometry has coincident landmarks")
    return MultiviewMarkerGeometry(
        marker_ids, tuple(tuple(map(float, point)) for point in xyz), quality,
        tuple((view.view_id, view.board_rms_px) for view in views),
        float(np.abs(centred @ axes[-1]).max()),
    )


def _recording_candidate(raw, manifest):
    mode, identity = manifest["mode"], manifest.get("identity", {})
    if not isinstance(raw, str) or not 1 <= len(raw) <= 64 * 1024:
        raise ValueError("Choose an optics candidate file up to 64 KiB")
    candidate = json.loads(raw)
    if (
        not isinstance(candidate, dict)
        or candidate.get("schema") != "openflight-real-shot-calibration-candidate-v1"
        or not identity.get("opened")
        or identity.get("opened") != candidate.get("camera_identity")
        or mode != candidate.get("mode")
        or manifest["id"] == candidate.get("recording_id")
    ):
        raise ValueError("Use a separate optics candidate with the same camera and native mode")
    board, optics = candidate.get("board"), candidate.get("optics")
    if not isinstance(board, dict) or not isinstance(optics, dict):
        raise ValueError("Optics candidate is missing checkerboard or optics data")
    board = _board(board)
    fit_rms, held_out = optics.get("fit_rms_px"), optics.get("held_out_rms_px")
    if (
        type(fit_rms) not in (int, float) or not 0 <= fit_rms < float("inf")
        or not isinstance(held_out, list) or not 3 <= len(held_out) <= 24
        or any(type(score) not in (int, float) or not 0 <= score <= 1 for score in held_out)
    ):
        raise ValueError("Optics candidate needs valid fit and held-out checkerboard scores")
    calibration = CheckerboardCalibration(
        (mode["width"], mode["height"]), np.asarray(optics.get("camera_matrix")),
        np.asarray(optics.get("distortion")), float(fit_rms), tuple(held_out),
    )
    return board, calibration


def _club_recording_candidate(data, manifest):
    board, calibration = _recording_candidate(data.get("optics_candidate_json"), manifest)
    if "club_board_square_size_mm" in data:
        board = _board({
            "columns": board.columns, "rows": board.rows,
            "square_size_mm": data["club_board_square_size_mm"],
        })
    return board, calibration


def _annotation_group(raw_group, *, minimum, evidence, stream, seen, max_points=5):
    image_size, frames = evidence
    views, provenance = [], []
    if not isinstance(raw_group, list) or not minimum <= len(raw_group) <= 24:
        raise ValueError(f"An annotation split requires {minimum} to 24 separate views")
    for item in raw_group:
        if not isinstance(item, dict) or set(item) != {
            "index", "frame_sha256", "board_pixels_px", "marker_pixels_px"
        }:
            raise ValueError("Invalid annotation view keys")
        index = item["index"]
        frame = frames.get(index) if type(index) is int else None
        if (
            frame is None or item["frame_sha256"] != frame["sha256"]
            or frame["sha256"] in seen
        ):
            raise ValueError("Every annotation must match a different recorded frame payload")
        markers = item["marker_pixels_px"]
        if not isinstance(markers, dict) or not 1 <= len(markers) <= max_points:
            raise ValueError(f"Use one to {max_points} independently observed point coordinates per view")
        read_payload(stream, frame)
        seen.add(frame["sha256"])
        ordered_pixels = np.asarray(item["board_pixels_px"], dtype="<f8")
        views.append(RegisteredMarkerView(str(index), image_size, ordered_pixels, markers))
        # The same frame can define a different board coordinate system if
        # its confirmed corners are ordered differently. The raw payload
        # digest alone cannot bind independently prepared coordinate sets.
        provenance.append({
            "index": index,
            "sha256": frame["sha256"],
            "ordered_board_pixels_sha256": sha256(ordered_pixels.tobytes(order="C")).hexdigest(),
        })
    return views, provenance


def _require_distinct_luminance(stream, manifest, rows, *, subject):
    """Reject repeated measured rasters, even if chroma gives a different payload SHA."""
    entries = {entry["index"]: entry for entry in manifest["frames"]}
    hashes = set()
    for row in rows:
        payload = read_payload(stream, entries[row["index"]])
        image = decode_recorded_luma(payload, manifest["mode"])
        digest = sha256(image.tobytes()).digest()
        if digest in hashes:
            raise ValueError(f"{subject} need distinct luminance images")
        hashes.add(digest)
    return hashes


def fit_recording_multiview_markers(stream, manifest, data):
    """Fit a recording-bound candidate from operator-supplied annotations, never save it."""
    candidate, _ = _fit_recording_multiview_candidate(stream, manifest, data)
    return candidate


def _fit_recording_multiview_candidate(stream, manifest, data):
    """Return the candidate with the separate in-memory set of checked luma hashes."""
    if data.get("rigid_board_attachment_confirmed") is not True:
        raise ValueError("Confirm that the checkerboard was rigidly attached to the club")
    annotations = data.get("annotations")
    if not isinstance(annotations, dict) or set(annotations) != {"fit_views", "validation_views"}:
        raise ValueError("Provide separate fit_views and validation_views arrays")
    raw_optics = data.get("optics_candidate_json")
    board, calibration = _club_recording_candidate(data, manifest)
    frames = {entry["index"]: entry for entry in manifest["frames"]}
    evidence, seen = (calibration.image_size, frames), set()
    fit, fit_provenance = _annotation_group(
        annotations["fit_views"], minimum=3, evidence=evidence, stream=stream, seen=seen
    )
    validation, validation_provenance = _annotation_group(
        annotations["validation_views"], minimum=2, evidence=evidence, stream=stream, seen=seen
    )
    checked_luminance = _require_distinct_luminance(
        stream, manifest, (*fit_provenance, *validation_provenance),
        subject="Marker fitting and held-out views",
    )
    geometry = calibrate_multiview_markers(
        calibration, board, fit, validation,
        max_board_rms_px=RECORDED_MAX_BOARD_RMS_PX, max_marker_error_px=2.0,
        min_ray_angle_deg=RECORDED_MIN_RAY_ANGLE_DEG,
    )
    return {
        "schema": "openflight-real-shot-multiview-marker-candidate-v1",
        "recording_id": manifest["id"],
        "camera_identity": manifest["identity"]["opened"],
        "mode": manifest["mode"],
        "optics_candidate_file_sha256": sha256(raw_optics.encode()).hexdigest(),
        "club_board": asdict(board),
        "fit_images": fit_provenance,
        "validation_images": validation_provenance,
        "geometry": asdict(geometry),
        "coordinate_system": "checkerboard_local_xyz_mm",
        "evidence_class": "candidate_from_operator_annotated_views",
        "face_origin_known": False,
        "face_surface_known": False,
        "metric_impact_ready": False,
        "physically_validated": False,
    }, checked_luminance
