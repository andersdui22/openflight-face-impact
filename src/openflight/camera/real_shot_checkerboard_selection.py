"""Suggest independent checkerboard splits from a bounded recording sample.

Image-space coverage and perspective determine the initial split. Matching
optics can improve one weak club fitting view before any marker annotation.
The original check split and the calibration fitter remain independent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from hashlib import sha256

import cv2 as cv
import numpy as np

from .checkerboard_calibration import (
    MIN_FIT_VIEWS,
    MIN_VALIDATION_VIEWS,
    Checkerboard,
    CheckerboardCalibration,
)
from .continuous_recording import read_payload
from .recording_observations import decode_recorded_luma

# OpenCV members are supplied by the native extension.
# pylint: disable=no-member,protected-access

_MIN_VIEWS = MIN_FIT_VIEWS + MIN_VALIDATION_VIEWS
_MIN_GRID_SHIFT = 0.015
_MIN_FIT_SCALE_RATIO = 1.15
_MIN_FIT_PERSPECTIVE_SPAN = 0.035
_BOARD_DIRECTION_ADVICE_DEG = 5.


@dataclass(frozen=True)
class CheckerboardViewSelection:
    """Frame indexes to fit/check, and image-space diagnostics, not a calibration."""

    fit_frame_indexes: tuple[int, ...]
    validation_frame_indexes: tuple[int, ...]
    sampled_frame_count: int
    distinct_raster_count: int
    complete_board_count: int
    distinct_projection_count: int
    fit_centre_span_fraction: tuple[float, float]
    fit_scale_ratio: float
    fit_perspective_span: float
    physically_validated: bool = False


@dataclass(frozen=True)
class _View:
    index: int
    quadrilateral: np.ndarray
    centre: np.ndarray
    scale: float
    perspective: np.ndarray
    board_pixels_px: np.ndarray

    @property
    def features(self) -> np.ndarray:
        """Project the observable diversity features into ranking space."""
        # Comparable terms for spatial coverage, size, and perspective variation.
        return np.r_[self.centre * 1.5, math.log(self.scale) * 0.45, self.perspective * 0.65]


def _projection(index, points, board, image_size) -> _View | None:
    if (
        points.shape != (board.rows * board.columns, 2)
        or not np.isfinite(points).all()
        or np.any(points < 0)
        or np.any(points >= image_size)
        or len(np.unique(points, axis=0)) != len(points)
    ):
        return None
    scaled = points / np.array(image_size)
    # The four outermost inner corners, in perimeter order.
    grid = scaled.reshape(board.rows, board.columns, 2)
    quad = grid[[0, 0, -1, -1], [0, -1, -1, 0]]
    cross = quad[:, 0] * np.roll(quad[:, 1], -1) - quad[:, 1] * np.roll(quad[:, 0], -1)
    scale = math.sqrt(abs(float(cross.sum())) / 2)
    if not cv.isContourConvex(quad.astype(np.float32)) or scale < 0.075:
        return None
    sides = np.linalg.norm(np.roll(quad, -1, axis=0) - quad, axis=1)
    # Unsigned opposite-edge foreshortening, independent of corner order.
    opposing = np.sort(np.abs(np.log(sides[:2] / sides[2:])))
    return _View(index, quad, quad.mean(axis=0), scale, opposing, points)


def _near_projection(left: _View, right: _View) -> bool:
    # Ignore lattice orientation flips, not just identical image bytes.
    for ordering in (right.quadrilateral, right.quadrilateral[::-1]):
        for shift in range(4):
            residual = left.quadrilateral - np.roll(ordering, shift, axis=0)
            if np.sqrt(np.mean(np.sum(residual**2, axis=1))) < _MIN_GRID_SHIFT:
                return True
    return False


def _observe_projection(image, index, board, size):
    found, corners = cv.findChessboardCornersSB(image, (board.columns, board.rows))
    if not found or corners is None:
        return None, False
    return _projection(index, corners.reshape(-1, 2), board, size), True


def _sample_geometry(stream, manifest, board, indices, *, excluded=(), excluded_indices=(), qualify=None):
    mode = manifest["mode"]
    size = (mode["width"], mode["height"])
    hashes, luminance, projections = set(), set(), []
    rejected_luma, rejected_views = set(), []
    for entry in excluded:
        image = decode_recorded_luma(read_payload(stream, entry), mode)
        luma = sha256(image.tobytes()).digest()
        if luma in rejected_luma:
            continue
        rejected_luma.add(luma)
        prior, _ = _observe_projection(image, entry["index"], board, size)
        if prior is not None:
            rejected_views.append(prior)
    complete_count = 0
    for entry in indices:
        payload = read_payload(stream, entry)
        digest = entry["sha256"]
        if digest in hashes or entry["index"] in excluded_indices:
            continue
        hashes.add(digest)
        image = decode_recorded_luma(payload, mode)
        luma = sha256(image.tobytes()).digest()
        if luma in luminance or luma in rejected_luma:
            continue
        luminance.add(luma)
        view, complete = _observe_projection(image, entry["index"], board, size)
        complete_count += complete
        if view is not None and not any(
            _near_projection(view, prior) for prior in (*rejected_views, *projections)
        ) and (qualify is None or qualify(view)):
            projections.append(view)
    return projections, len(luminance), complete_count


def _rank_candidates(candidates: list[_View], count: int) -> list[_View]:
    # The initial anchor has the largest board, with candidates sorted by original
    # index for deterministic ties. Then greedily choose diverse projections.
    available = sorted(candidates, key=lambda view: view.index)
    ranked = [available.pop(max(range(len(available)), key=lambda i: available[i].scale))]
    while len(ranked) < count:
        features = np.array([view.features for view in ranked])
        index = max(
            range(len(available)),
            key=lambda i: np.linalg.norm(features - available[i].features, axis=1).min(),
        )
        ranked.append(available.pop(index))
    return ranked


def _fit_diagnostics(views: list[_View]) -> tuple[tuple[float, float], float, float]:
    centres = np.array([view.centre for view in views])
    span = tuple(map(float, np.ptp(centres, axis=0)))
    scales = [view.scale for view in views]
    scale_ratio = max(scales) / min(scales)
    perspective = float(np.ptp([view.perspective for view in views], axis=0).max())
    if scale_ratio < _MIN_FIT_SCALE_RATIO or perspective < _MIN_FIT_PERSPECTIVE_SPAN:
        raise ValueError(
            "Sampled checkerboard fit views need more variation in size and perspective; "
            "move the board nearer/farther and tilt it in different directions"
        )
    return span, scale_ratio, perspective


def _qualify_optics_fit(initial, unused):
    try:
        return initial, _fit_diagnostics(initial)
    except ValueError:
        # Only original views not yet assigned to either role. No intrinsic
        # fit or held-out result influences the choice. Keep the primary
        # largest-board frame and exchange no more than one fitting view.
        candidates = []
        for spare in unused:
            for slot in range(1, len(initial)):
                proposed = initial[:slot] + [spare] + initial[slot + 1:]
                try:
                    diagnostics = _fit_diagnostics(proposed)
                except ValueError:
                    continue
                span, scale, perspective = diagnostics
                support = min(scale / _MIN_FIT_SCALE_RATIO, perspective / _MIN_FIT_PERSPECTIVE_SPAN)
                rank = (-round(support, 9), -round(sum(span), 9), spare.index, initial[slot].index)
                candidates.append((rank, proposed, diagnostics))
        if not candidates:
            raise
        _, selected, diagnostics = min(candidates, key=lambda row: row[0])
        return selected, diagnostics


def _verified_projections(  # pylint: disable=too-many-arguments
    stream, manifest, board, max_samples, minimum, *, excluded=(), excluded_indices=(), qualify=None,
):
    mode = manifest["mode"]
    if not 80 <= mode["width"] <= 1920 or not 80 <= mode["height"] <= 1200:
        raise ValueError("Checkerboard selection requires frames between 80×80 and 1920×1200")
    entries = sorted(manifest["frames"], key=lambda entry: entry["index"])
    count = min(max_samples, len(entries))
    if count < minimum:
        raise ValueError(f"Recording contains fewer than {minimum} frames")
    sampled = [entries[index] for index in np.linspace(0, len(entries) - 1, count, dtype=int)]
    try:
        projections, rasters, complete = _sample_geometry(
            stream, manifest, board, sampled, excluded=excluded,
            excluded_indices=excluded_indices, qualify=qualify,
        )
    except cv.error as error:
        raise ValueError("OpenCV could not inspect the sampled checkerboard frames") from error
    return projections, rasters, complete, count


def suggest_recording_checkerboard_views(
    stream, manifest, board: Checkerboard, *, max_samples: int = 36
) -> CheckerboardViewSelection:
    """Choose one deterministic 10/3 split without fitting any intrinsics.

    Only sampled payloads are read and hash verified, on a uniformly spaced
    set of original frame indexes. No failed held-out fit should be retried
    by silently swapping its views. A separate fitting step is required.
    """
    if not isinstance(board, Checkerboard) or not (
        3 <= board.columns <= 20 and 3 <= board.rows <= 20
    ):
        raise ValueError("Checkerboard selection needs 3–20 inner corners per axis")
    board.object_points()
    if not isinstance(max_samples, int) or isinstance(max_samples, bool) or not (
        _MIN_VIEWS <= max_samples <= 48
    ):
        raise ValueError("Choose a sampling budget of 13 to 48 frames")
    projections, rasters, complete, count = _verified_projections(
        stream, manifest, board, max_samples, _MIN_VIEWS,
    )
    if len(projections) < _MIN_VIEWS:
        raise ValueError(
            f"Only {len(projections)} geometrically distinct usable checkerboard views "
            f"in {count} sampled frames; need at least {_MIN_VIEWS} (10 fit and 3 held out)"
        )
    ranked = _rank_candidates(projections, _MIN_VIEWS)
    # Reserve diverse early/middle/later coverage from the geometry ranking
    # before any optimizer sees the split.
    reserved = {2, 6, 10}
    fit = [view for index, view in enumerate(ranked) if index not in reserved]
    validation = [view for index, view in enumerate(ranked) if index in reserved]
    assigned = {view.index for view in ranked}
    fit, (span, scale_ratio, perspective) = _qualify_optics_fit(
        fit, (view for view in projections if view.index not in assigned),
    )
    return CheckerboardViewSelection(
        tuple(sorted(view.index for view in fit)),
        tuple(sorted(view.index for view in validation)),
        count, rasters, complete, len(projections), span, scale_ratio, perspective,
    )


def _folded_board_rays(views, board, calibration):
    # The marker fitter itself imports the image-only checkerboard selector.
    from .real_shot_multiview_calibration import (  # pylint: disable=import-outside-toplevel
        _board_pose,
        _Evidence,
    )

    objects = np.ascontiguousarray(board.object_points(), dtype=np.float64)
    center = objects.mean(axis=0)
    evidence = _Evidence(calibration, board, 1., 2., _BOARD_DIRECTION_ADVICE_DEG)
    folded = {}
    for view in views:
        try:
            pose, _ = _board_pose(
                cv, objects, np.ascontiguousarray(view.board_pixels_px, dtype=np.float64), evidence,
            )
        except (ValueError, cv.error, np.linalg.LinAlgError):
            continue
        direction = pose.inverse().translation_mm - center
        length = np.linalg.norm(direction)
        if not np.isfinite(length) or length <= 0:
            continue
        # Unconfirmed axes permit sign flips, and square boards also
        # permit swapping X and Y. Folding gives a conservative angle.
        unit = np.abs(direction / length)
        if board.columns == board.rows:
            unit[:2] = np.sort(unit[:2])
        folded[view.index] = unit
    return folded


def _separation_deg(rays):
    cosine = float(np.clip(np.min(rays @ rays.T), 0, 1))
    return math.degrees(math.acos(cosine))


def _board_report(status):
    return {
        "basis": "unconfirmed_board_center_only", "physically_validated": False, "status": status,
    }


def _board_direction_precheck(views, board, calibration, *, spares=()):
    folded = _folded_board_rays(views, board, calibration)
    if len(folded) != len(views):
        return _board_report("unavailable")
    fit_rays = np.asarray([folded[view.index] for view in views])
    separation = _separation_deg(fit_rays)
    if separation >= _BOARD_DIRECTION_ADVICE_DEG:
        return _board_report("board_direction_separation_seen")
    if spares:
        alternatives = _folded_board_rays(spares, board, calibration)
        improvement = [
            (_separation_deg(np.vstack((np.delete(fit_rays, slot, axis=0), direction))),
             index, slot)
            for index, direction in alternatives.items()
            for slot in range(1, len(fit_rays))
        ]
        if improvement:
            # Keep the first view for marker labelling. On equal geometric
            # support, prefer the existing earlier view, as before.
            score, index, slot = min(
                improvement, key=lambda row: (-round(row[0], 9), row[1], -row[2]),
            )
            # Avoid a swap based on a marginal difference in the pose proxy.
            if score >= max(_BOARD_DIRECTION_ADVICE_DEG, separation + 1.):
                return {
                    **_board_report("board_direction_separation_seen"),
                    "fit_frame_reselected": True,
                    "alternate_fitting_index": index,
                    "replaced_fitting_index": views[slot].index,
                }
    return _board_report("more_sideways_separation_needed")



def _marker_like_components_outside_board(image, view, board):
    # The correspondence module depends on the calibration scene selector.
    from .real_shot_recorded_correspondence import _candidate_pixels  # pylint: disable=import-outside-toplevel

    cols, rows = board.columns - 1, board.rows - 1
    grid = np.float32(((0, 0), (cols, 0), (cols, rows), (0, rows)))
    edge = np.float32(((-1, -1), (cols+1, -1), (cols+1, rows+1), (-1, rows+1)))
    projected = (view.quadrilateral * image.shape[::-1]).astype(np.float32)
    matrix = cv.getPerspectiveTransform(grid, projected)
    homogeneous = np.column_stack((edge, np.ones(4))) @ matrix.T
    weights = homogeneous[:, 2]
    if not (np.all(weights > 1e-9) or np.all(weights < -1e-9)):
        return None
    outline = (homogeneous[:, :2] / weights[:, None]).astype(np.float32)
    if not np.isfinite(outline).all() or not cv.isContourConvex(outline):
        return None
    try:
        candidates = _candidate_pixels(
            image, 100,
            accept_pixel=lambda point: cv.pointPolygonTest(outline, tuple(point), False) < 0,
        )
    except ValueError:
        return None
    return len(candidates)


def _prioritize_visible_anchor(stream, manifest, board, candidates):
    """Order fitting originals only; count unlabelled candidates before human review."""
    frames = {entry["index"]: entry for entry in manifest["frames"]}
    evidence = []
    for view in candidates:
        image = decode_recorded_luma(read_payload(stream, frames[view.index]), manifest["mode"])
        count = _marker_like_components_outside_board(image, view, board)
        evidence.append((view, count))
    plausible = [row for row in evidence if row[1] in (4, 5)]
    report = {"basis": "unlabelled_component_hint", "physically_validated": False}
    if evidence[0][1] in (4, 5):
        view, count = evidence[0]
    elif len(plausible) == 1:
        view, count = plausible[0]
    else:
        return candidates, {**report, "status": "no_unique_hint"}
    return [view, *[item for item in candidates if item.index != view.index]], {
        **report, "status": "first_fit_hint", "index": view.index, "candidate_count": count,
    }


def _club_pose_preflight(board, calibration):
    from .real_shot_board_annotation import _orientation_choices  # pylint: disable=import-outside-toplevel
    from .real_shot_multiview_calibration import (  # pylint: disable=import-outside-toplevel
        RECORDED_MAX_BOARD_RMS_PX,
        RECORDED_MIN_RAY_ANGLE_DEG,
        _checked_board_pose,
        _Evidence,
    )

    objects = np.ascontiguousarray(board.object_points(), dtype=np.float64)
    evidence = _Evidence(calibration, board, RECORDED_MAX_BOARD_RMS_PX, 2., RECORDED_MIN_RAY_ANGLE_DEG)

    def verify(index, choices):
        return max(
            _checked_board_pose(cv, objects, np.asarray(pixels), evidence, view_id=index)[1]
            for pixels in choices
        )

    def qualify(view):
        choices = _orientation_choices(view.board_pixels_px, board.columns, board.rows)
        return verify(view.index, (choice["board_pixels_px"] for choice in choices))

    return qualify, verify


def _repair_club_views(stream, manifest, repair, verify, replace_index):
    from .real_shot_multiview_calibration import _annotation_group  # pylint: disable=import-outside-toplevel

    if not isinstance(repair, dict) or set(repair) != {"fit_views", "validation_views"}:
        raise ValueError("Provide separate fit and check annotations to recheck")
    frames = {entry["index"]: entry for entry in manifest["frames"]}
    dimensions = manifest["mode"]["width"], manifest["mode"]["height"]
    retained, rejected, seen, excluded = {}, [], set(), []
    for role, rows in repair.items():
        views, provenance = _annotation_group(
            rows, minimum=0, evidence=(dimensions, frames), stream=stream, seen=seen,
        )
        retained[role] = []
        for view, receipt in zip(views, provenance, strict=True):
            index = receipt["index"]
            if index == replace_index:
                excluded.append(frames[index])
                rejected.append({"index": index, "role": role, "reason": "Operator requested a different original frame"})
                continue
            try:
                verify(index, (view.board_pixels_px,))
            except ValueError as error:
                rejected.append({"index": index, "role": role, "reason": str(error)})
            else:
                retained[role].append(index)
                excluded.append(frames[index])
    if replace_index is not None and not any(
        item["index"] == replace_index for item in rejected
    ):
        raise ValueError("Select an existing annotated frame to replace")
    return retained, rejected, excluded


def _pose_reviewed_projections(stream, manifest, board, calibration, repair, *, assisted_hashes, replace_index):
    from .real_shot_multiview_calibration import RECORDED_MAX_BOARD_RMS_PX  # pylint: disable=import-outside-toplevel
    qualify, verify = _club_pose_preflight(board, calibration)
    retained, rejected, excluded = _repair_club_views(
        stream, manifest, repair, verify, replace_index,
    ) if repair is not None else ({"fit_views": [], "validation_views": []}, [], [])
    if (not isinstance(assisted_hashes, (tuple, list)) or len(assisted_hashes) > 48
            or any(not isinstance(digest, str) or len(digest) != 64 for digest in assisted_hashes)):
        raise ValueError("Invalid assisted frame hashes")
    assisted = set(assisted_hashes)
    withheld = {row["index"] for row in rejected}
    for entry in manifest["frames"]:
        if entry["sha256"] in assisted and entry["index"] not in retained["fit_views"]:
            excluded.append(entry)
    if any(entry["index"] in retained["validation_views"] and entry["sha256"] in assisted
           for entry in manifest["frames"]):
        raise ValueError("A model-assisted view cannot be retained for independent validation")
    checks, failures = {}, {}

    def qualify_candidate(view):
        if view.index not in checks and view.index not in failures:
            try:
                checks[view.index] = qualify(view)
            except ValueError as error:
                failures[view.index] = {"index": view.index, "reason": str(error)}
        return view.index in checks

    needed = sum(max(0, minimum - len(retained[role])) for role, minimum in (
        ("fit_views", 3), ("validation_views", 2),
    ))
    results = _verified_projections(
        stream, manifest, board, 36, 1, excluded=excluded, excluded_indices=withheld, qualify=qualify_candidate,
    )
    if len(results[0]) < needed and len(manifest["frames"]) > 36:
        expanded = _verified_projections(
            stream, manifest, board, 96, 1, excluded=excluded, excluded_indices=withheld, qualify=qualify_candidate,
        )
        # The denser grid is not necessarily a superset of the first sample.
        merged = list(results[0])
        for view in expanded[0]:
            if not any(_near_projection(view, prior) for prior in merged):
                merged.append(view)
        results = merged, expanded[1], expanded[2], expanded[3]
    report = {
        "board": {"columns": board.columns, "rows": board.rows, "square_size_mm": board.square_size_mm},
        "max_board_rms_px": RECORDED_MAX_BOARD_RMS_PX,
        "rejected_views": sorted([*rejected, *failures.values()], key=lambda row: row["index"]),
        "qualified_frames": len(checks) + sum(map(len, retained.values())),
        "suitable_alternatives": len(results[0]),
        "additional_views_needed": max(0, needed - len(results[0])),
    }
    return results, retained, report


def _repair_club_plan(projections, retained, frames, report):
    remaining = sum(max(0, minimum - len(retained[role])) for role, minimum in (
        ("fit_views", 3), ("validation_views", 2),
    ))
    ranked = iter(_rank_candidates(projections, min(remaining, len(projections)))
                  if remaining and projections else ())
    result = {}
    for role, minimum in (("fit_views", 3), ("validation_views", 2)):
        indices = retained[role]
        primary = indices[:minimum]
        for _ in range(minimum - len(primary)):
            view = next(ranked, None)
            if view is not None:
                primary = [*primary, view.index]
        result[role] = [{"index": index, "frame_sha256": frames[index]} for index in primary]
    spare = next((view for view in projections if all(
        row["index"] != view.index for group in result.values() for row in group
    )), None)
    if spare is not None and not report["additional_views_needed"] and len(retained["fit_views"]) <= 3:
        result["supplemental_fit_view"] = {"index": spare.index, "frame_sha256": frames[spare.index]}
    return {**result, "retained": retained, "pose_precheck": report, "physically_validated": False}


def suggest_club_annotation_views(
    stream, manifest, board, *, calibration=None, prefer_visible_marker_anchor=False,
    repair=None, assisted_hashes=(), replace_index=None,
):
    """Propose three fit and two disjoint review frames before reading any dots.

    Compatible optics can improve one weak fitting view before annotation.
    The two independent check receipts are fixed before that refinement.
    """
    if manifest.get("state") != "complete":
        raise ValueError("Finish the original club-and-checkerboard recording first")
    if replace_index is not None and (type(replace_index) is not int or repair is None):
        raise ValueError("Frame replacement requires an existing annotation review")
    mode = manifest["mode"]
    frames = {entry["index"]: entry["sha256"] for entry in manifest["frames"]}
    advisory = {}
    if isinstance(calibration, CheckerboardCalibration) and calibration.image_size == (
        mode["width"], mode["height"],
    ):
        (projections, rasters, complete, count), retained, report = _pose_reviewed_projections(
            stream, manifest, board, calibration, repair,
            assisted_hashes=assisted_hashes, replace_index=replace_index,
        )
        if repair is not None or len(projections) < 5:
            return _repair_club_plan(projections, retained, frames, report)
        advisory["pose_precheck"] = report
    elif repair is not None:
        raise ValueError("Rechecking annotated frames requires optics for the original camera mode")
    else:
        projections, rasters, complete, count = _verified_projections(stream, manifest, board, 36, 5)

    if len(projections) < 5:
        raise ValueError(
            f"Found {len(projections)} distinct board views in {count} sampled frames; "
            "need 3 fitting and 2 separate check views. Keep the board attached to the club "
            "and vary the position and tilt while keeping the entire board in view."
        )
    ranked = _rank_candidates(projections, 5)
    fit = [ranked[i] for i in (0, 1, 3)]
    held_out = [ranked[i] for i in (2, 4)]
    if "pose_precheck" in advisory:
        reserved = {view.index for view in ranked}
        spare = {view.index: view for view in projections if view.index not in reserved}
        report = _board_direction_precheck(fit, board, calibration, spares=tuple(spare.values()))
        replacement = report.get("alternate_fitting_index")
        if replacement is not None:
            replaced = report["replaced_fitting_index"]
            fit = [spare[replacement] if view.index == replaced else view for view in fit]
        advisory["board_direction_precheck"] = report
    # Preselect an optional additional fit original without reading markers or
    # looking at any residual from a club fit. Leave the check split untouched.
    reserved = {view.index for view in ranked + fit}
    selected_features = np.asarray([view.features for view in fit])
    remaining = [view for view in projections if view.index not in reserved]
    if remaining:
        extra = min(remaining, key=lambda view: (
            -float(np.linalg.norm(selected_features - view.features, axis=1).min()), view.index,
        ))
        advisory["supplemental_fit_view"] = {
            "index": extra.index, "frame_sha256": frames[extra.index],
        }
    if prefer_visible_marker_anchor:
        fit, advisory["fit_anchor_precheck"] = _prioritize_visible_anchor(
            stream, manifest, board, fit,
        )
    return {
        **{
            role: [
                {"index": view.index, "frame_sha256": frames[view.index]} for view in group
            ]
            for role, group in zip(("fit_views", "validation_views"), (fit, held_out), strict=True)
        },
        **advisory,
        "sampled_frame_count": count,
        "distinct_raster_count": rasters,
        "complete_board_count": complete,
        "physically_validated": False,
    }
