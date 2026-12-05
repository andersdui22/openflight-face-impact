"""Conservative correspondence suggestions across board-registered still views.

A single labelled image cannot recover 3D geometry. Use seed geometry from
the existing multi-view fitter and a fully labelled anchor to verify its
orientation and IDs. Only measured target candidate pixels are returned as
matches; projected points are gates, never substitute observations.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import cv2 as cv
import numpy as np

from .calibrated_rays import calibrated_pixel_rays
from .checkerboard_calibration import Checkerboard, CheckerboardCalibration
from .real_shot_multiview_calibration import (
    MultiviewMarkerGeometry,
    RegisteredMarkerView,
    _board_pose,
    _Evidence,
    _positive_limit,
)

# OpenCV members are supplied by the native extension.
# pylint: disable=no-member


@dataclass(frozen=True)
class UnlabelledMarkerView:
    """One view with explicitly ordered board corners and candidate pixel pairs."""

    view_id: str
    image_size: tuple[int, int]
    board_pixels_px: np.ndarray
    marker_candidate_pixels_px: np.ndarray


@dataclass(frozen=True)
class CandidateCorrespondence:
    """A suggested ID for an actual candidate; neither estimated position nor truth."""

    marker_id: str
    candidate_index: int
    pixel_xy: tuple[float, float]
    reprojection_error_px: float
    margin_px: float | None


@dataclass(frozen=True)
class MarkerCorrespondence:
    """One record per target view; unmatched candidates are not confirmed reflections."""

    view_id: str
    anchor_view_id: str
    board_rms_px: float
    matches: tuple[CandidateCorrespondence, ...]
    abstentions: tuple[tuple[str, str], ...]
    unmatched_candidate_indexes: tuple[int, ...]
    physically_validated: bool = False


@dataclass(frozen=True)
class _Reference:
    evidence: _Evidence
    xyz: np.ndarray
    max_error: float
    min_margin: float


def _reference(calibration, board, geometry, limits) -> _Reference:
    if not isinstance(calibration, CheckerboardCalibration) or not isinstance(board, Checkerboard):
        raise ValueError("A calibrated camera and known checkerboard are required")
    if not isinstance(geometry, MultiviewMarkerGeometry):
        raise ValueError("A multi-view fitted board-local reference is required")
    ids = geometry.marker_ids
    xyz = np.asarray(geometry.marker_xyz_board_mm)
    valid_labels = (
        len(ids) in (4, 5) and all(isinstance(label, str) and label.strip() for label in ids)
        and len(set(ids)) == len(ids)
        and tuple(quality.marker_id for quality in geometry.marker_quality) == ids
    )
    valid_points = (
        xyz.shape == (len(ids), 3) and xyz.dtype.kind in "iuf"
        and np.isfinite(xyz).all() and len(np.unique(xyz, axis=0)) == len(ids)
    )
    if not valid_labels or not valid_points:
        raise ValueError("Reference needs four or five unique labelled metric marks")
    for quality in geometry.marker_quality:
        fit, test = set(quality.fit_view_ids), set(quality.held_out_view_ids)
        if len(fit) < 3 or len(test) < 2 or not fit.isdisjoint(test):
            raise ValueError("Reference needs distinct fit and held-out evidence for each marker")
    if not all(map(_positive_limit, limits)):
        raise ValueError("Association limits must be positive and finite")
    board_rms, error, margin = limits
    if margin > error:
        raise ValueError("Minimum assignment margin cannot exceed the assignment error limit")
    return _Reference(_Evidence(calibration, board, board_rms, error, 5.0), xyz, error, margin)


def _project_marks(view, reference):
    objects = np.ascontiguousarray(reference.evidence.board.object_points(), dtype=np.float64)
    corners = np.asarray(view.board_pixels_px)
    if (
        corners.shape != (len(objects), 2) or corners.dtype.kind not in "iuf"
        or len(np.unique(corners, axis=0)) != len(objects)
    ):
        raise ValueError("Provide all distinct and consistently ordered checkerboard corners")
    calibration = reference.evidence.calibration
    calibrated_pixel_rays(calibration, corners, image_size=view.image_size)
    pose, rms = _board_pose(
        cv, objects, np.ascontiguousarray(corners, dtype=np.float64), reference.evidence
    )
    camera = pose.apply(reference.xyz)
    if np.any(camera[:, 2] <= 0):
        raise ValueError("Seed marker geometry does not lie in front of this camera")
    zeros = np.zeros(3)
    predicted, _ = cv.projectPoints(
        camera, zeros, zeros, calibration.camera_matrix, calibration.distortion,
    )
    projected = predicted.reshape(-1, 2)
    if not np.isfinite(projected).all():
        raise ValueError("Seed marker projection is not finite")
    return projected, rms


def _candidate_pixels(raw, view, calibration):
    points = np.asarray(raw)
    if points.shape in ((0,), (0, 2)):
        return np.empty((0, 2))
    if (
        points.ndim != 2 or points.shape[1] != 2 or not 1 <= len(points) <= 12
        or points.dtype.kind not in "iuf" or len(np.unique(points, axis=0)) != len(points)
    ):
        raise ValueError("Provide up to twelve distinct candidate pixel pairs")
    calibrated_pixel_rays(calibration, points, image_size=view.image_size)
    return points


def _competing_margin(errors, row, column):
    chosen = errors[row, column]
    rival_pixels = np.delete(errors[row], column)
    rival_ids = np.delete(errors[:, column], row)
    competitor = min(np.min(rival_pixels, initial=np.inf), np.min(rival_ids, initial=np.inf))
    return float(competitor - chosen)


def _match(predicted, candidates, labels, size, reference):
    visible = np.all((predicted >= 0) & (predicted < size), axis=1)
    errors = np.linalg.norm(predicted[:, None] - candidates, axis=2)
    errors[~visible] = np.inf
    matches, abstentions = [], []
    for row, label in enumerate(labels):
        if not visible[row]:
            abstentions.append((label, "outside_view"))
            continue
        if candidates.size == 0 or np.min(errors[row]) > reference.max_error:
            abstentions.append((label, "no_candidate_within_gate"))
            continue
        column = int(np.argmin(errors[row]))
        margin = _competing_margin(errors, row, column)
        if margin < reference.min_margin:
            abstentions.append((label, "competing_candidate_or_identity"))
            continue
        matches.append(CandidateCorrespondence(
            label, column, tuple(map(float, candidates[column])),
            float(errors[row, column]), margin if np.isfinite(margin) else None,
        ))
    return tuple(matches), tuple(abstentions)


def associate_registered_candidates(  # pylint: disable=too-many-arguments
    calibration: CheckerboardCalibration,
    board: Checkerboard,
    geometry: MultiviewMarkerGeometry,
    anchor: RegisteredMarkerView,
    target: UnlabelledMarkerView,
    *,
    max_board_rms_px: float,
    max_assignment_error_px: float,
    min_assignment_margin_px: float,
) -> MarkerCorrespondence:
    """Suggest mutual unambiguous one-to-one matches. Never force completeness.

    Registration requires the same checkerboard rigidly mounted to the club
    and the confirmed physical ordering of its corners in both images. An
    already fitted target is not an independent use of this suggestion.
    """
    limits = max_board_rms_px, max_assignment_error_px, min_assignment_margin_px
    reference = _reference(calibration, board, geometry, limits)
    if not isinstance(anchor, RegisteredMarkerView) or not isinstance(target, UnlabelledMarkerView):
        raise ValueError("Provide one fully labelled anchor and one unlabelled target")
    if any(not isinstance(v.view_id, str) or not v.view_id.strip() for v in (anchor, target)) or (
        anchor.view_id == target.view_id
        or np.array_equal(anchor.board_pixels_px, target.board_pixels_px)
        or any(
            target.view_id in quality.fit_view_ids or target.view_id in quality.held_out_view_ids
            for quality in geometry.marker_quality
        )
    ):
        raise ValueError("Target must be distinct from the anchor and fitted reference views")
    labels = geometry.marker_ids
    if not isinstance(anchor.marker_pixels_px, Mapping):
        raise ValueError("Anchor needs all distinct observed marker IDs")
    if set(anchor.marker_pixels_px) != set(labels):
        raise ValueError("Anchor needs all distinct observed marker IDs")
    anchor_points = _candidate_pixels(
        [anchor.marker_pixels_px[label] for label in labels], anchor, calibration
    )
    candidates = _candidate_pixels(target.marker_candidate_pixels_px, target, calibration)
    try:
        anchor_predicted, _ = _project_marks(anchor, reference)
        anchor_matches, abstentions = _match(
            anchor_predicted, anchor_points, labels, anchor.image_size, reference
        )
        if abstentions or any(item.candidate_index != i for i, item in enumerate(anchor_matches)):
            raise ValueError("Anchor labels do not uniquely agree with the metric geometry")
        target_predicted, rms = _project_marks(target, reference)
    except cv.error as error:
        raise ValueError("Could not register the checkerboard views") from error
    matches, abstentions = _match(
        target_predicted, candidates, labels, target.image_size, reference
    )
    used = {item.candidate_index for item in matches}
    return MarkerCorrespondence(
        target.view_id, anchor.view_id, rms, matches, abstentions,
        tuple(index for index in range(len(candidates)) if index not in used),
    )
