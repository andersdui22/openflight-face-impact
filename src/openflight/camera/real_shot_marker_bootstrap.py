"""Suggest fit-only associations from an explicit labelled, board-registered anchor.

Returned pixels come from target candidates, never the projections. This
helper does not fit a final calibration: separately reviewed observations
and independently annotated held-out evidence remain required.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import combinations

import cv2 as cv
import numpy as np

from .checkerboard_calibration import Checkerboard, CheckerboardCalibration
from .real_shot_marker_correspondence import UnlabelledMarkerView, _candidate_pixels
from .real_shot_multiview_calibration import (
    RegisteredMarkerView,
    _Evidence,
    _positive_limit,
    _ray_intersection,
    _register_views,
    _RegisteredView,
)

# OpenCV functions are provided by its native extension.
# pylint: disable=no-member


@dataclass(frozen=True)
class BootstrapObservation:
    """Suggested local ID for a real target candidate."""

    marker_id: str
    view_id: str
    candidate_index: int
    pixel_xy: tuple[float, float]


@dataclass(frozen=True)
class BootstrapMarkerPrefill:
    """Geometry proposals for fit only, never independent ground truth."""

    anchor_view_id: str
    suggested_observations: tuple[BootstrapObservation, ...]
    abstentions: tuple[tuple[str, str], ...]
    independent_held_out_required: bool = True
    physically_validated: bool = False


@dataclass(frozen=True)
class _Search:
    views: tuple[_RegisteredView, ...]
    evidence: _Evidence
    margin: float


def _triangulate(supports, search):
    views = [
        replace(search.views[index], marker_rays_board={
            "ray": search.views[index].marker_rays_board[key],
        }) for index, key in supports
    ]
    try:
        return _ray_intersection("ray", views, search.evidence.min_ray_angle_deg)[0]
    except (ValueError, np.linalg.LinAlgError):
        return None


def _closest(view, pixel, search):
    keys = tuple(view.marker_pixels_px)
    candidates = np.asarray(list(view.marker_pixels_px.values()))
    errors = np.linalg.norm(candidates - pixel, axis=1)
    order = np.argsort(errors)
    best = order[0]
    if errors[best] > search.evidence.max_marker_error_px or (
        len(order) > 1 and errors[order[1]] - errors[best] < search.margin
    ):
        return None
    return keys[best]


def _support_set(point, label, search):
    optics = search.evidence.calibration
    result, zero = [], np.zeros(3)
    for index, view in enumerate(search.views):
        camera = view.camera_from_board.apply(point.reshape((1, 3)))
        if camera[0, 2] <= 0:
            continue
        projected = cv.projectPoints(camera, zero, zero, optics.camera_matrix, optics.distortion)
        pixel = projected[0].ravel()
        if np.isfinite(pixel).all():
            key = _closest(view, pixel, search)
            if key is not None:
                result.append((index, key))
    return tuple(result) if result and result[0] == (0, label) else ()


def _has_diverse_trio(supports, search):
    rays = {i: search.views[i].marker_rays_board[key] for i, key in supports}
    cutoff = np.cos(np.deg2rad(search.evidence.min_ray_angle_deg))
    for first, second in combinations((index for index in rays if index != 0), 2):
        alignments = (rays[0] @ rays[first], rays[0] @ rays[second], rays[first] @ rays[second])
        if max(map(abs, alignments)) <= cutoff:
            return True
    return False


def _solve_label(label, search):
    solutions = set()
    for index, view in enumerate(search.views[1:], 1):
        for key in view.marker_pixels_px:
            seed = ((0, label), (index, key))
            point = _triangulate(seed, search)
            if point is None:
                continue
            supports = _support_set(point, label, search)
            if (seed[1] not in supports or len(supports) < 3
                    or not _has_diverse_trio(supports, search)):
                continue
            refined = _triangulate(supports, search)
            if refined is not None and _support_set(refined, label, search) == supports:
                solutions.add(supports)
    if not solutions:
        return (), "insufficient_diverse_consensus"
    if len(solutions) != 1:
        return (), "rival_geometric_assignments"
    return next(iter(solutions)), ""


def _prepare_views(anchor, target_fit_views, evidence):
    if (not isinstance(anchor, RegisteredMarkerView) or not isinstance(anchor.view_id, str)
            or not anchor.view_id.strip() or not isinstance(anchor.marker_pixels_px, Mapping)
            or len(anchor.marker_pixels_px) not in (4, 5)):
        raise ValueError("Provide a fully labelled anchor with four or five observed local IDs")
    anchor_corners = np.asarray(anchor.board_pixels_px, dtype=np.float64)
    seen_ids, seen_corners = {anchor.view_id}, {anchor_corners.tobytes()}
    views = [anchor]
    for target in target_fit_views:
        if not isinstance(target, UnlabelledMarkerView):
            raise ValueError("Provide unlabelled target fit views")
        key = np.asarray(target.board_pixels_px, dtype=np.float64).tobytes()
        if (not isinstance(target.view_id, str) or not target.view_id.strip()
                or target.view_id in seen_ids or key in seen_corners):
            raise ValueError("Use distinct fit views and distinct checkerboard projections")
        seen_ids.add(target.view_id)
        seen_corners.add(key)
        pixels = _candidate_pixels(target.marker_candidate_pixels_px, target, evidence.calibration)
        if pixels.size:
            views.append(RegisteredMarkerView(
                target.view_id, target.image_size, target.board_pixels_px,
                {str(index): tuple(pixel) for index, pixel in enumerate(pixels)},
            ))
    return _register_views(cv, views, evidence)


def _collect(views, solutions):
    used, overlaps = {}, set()
    for label, (track, _) in solutions.items():
        for key in track[1:]:
            if key in used:
                overlaps.update((label, used[key]))
            else:
                used[key] = label
    suggestions, abstentions = [], []
    for label, (track, reason) in solutions.items():
        if label in overlaps or not track:
            abstentions.append((label, "shared_candidate" if label in overlaps else reason))
            continue
        for index, key in track[1:]:
            view = views[index]
            suggestions.append(BootstrapObservation(
                label, view.view_id, int(key), tuple(map(float, view.marker_pixels_px[key])),
            ))
    return tuple(suggestions), tuple(abstentions)


def bootstrap_registered_marker_prefill(  # pylint: disable=too-many-arguments
    calibration: CheckerboardCalibration,
    board: Checkerboard,
    anchor: RegisteredMarkerView,
    target_fit_views: Sequence[UnlabelledMarkerView],
    *,
    max_board_rms_px: float,
    max_reprojection_error_px: float,
    min_assignment_margin_px: float,
    min_ray_angle_deg: float,
) -> BootstrapMarkerPrefill:
    """Require three pairwise diverse registered views and reject competing models."""
    if not isinstance(calibration, CheckerboardCalibration) or not isinstance(board, Checkerboard):
        raise ValueError("A calibrated camera and metric checkerboard are required")
    if not 2 <= len(target_fit_views) <= 8:
        raise ValueError("Provide two to eight target fit views in addition to the anchor")
    if not all(map(_positive_limit, (
        max_board_rms_px, max_reprojection_error_px, min_assignment_margin_px, min_ray_angle_deg,
    ))):
        raise ValueError("Bootstrap limits must be positive and finite")
    if not 1 <= min_ray_angle_deg <= 45 or min_assignment_margin_px > max_reprojection_error_px:
        raise ValueError("Bootstrap parallax or margin is outside its allowed range")
    evidence = _Evidence(
        calibration, board, max_board_rms_px, max_reprojection_error_px, min_ray_angle_deg,
    )
    try:
        views = _prepare_views(anchor, target_fit_views, evidence)
        search = _Search(views, evidence, min_assignment_margin_px)
        solutions = {label: _solve_label(label, search) for label in views[0].marker_pixels_px}
    except cv.error as error:
        raise ValueError("Could not resolve registration and triangulation") from error
    suggestions, abstentions = _collect(views, solutions)
    return BootstrapMarkerPrefill(anchor.view_id, suggestions, abstentions)
