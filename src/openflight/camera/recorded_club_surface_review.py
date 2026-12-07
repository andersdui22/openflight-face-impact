"""Review a surface from separately observed physical points in original board views."""

from dataclasses import asdict
from hashlib import sha256
from math import isfinite
from re import fullmatch

import numpy as np

from .board_face_datum_review import (
    BoardFaceEvidence,
    _check_data,
    review_board_face_datum,
    review_board_face_surface,
)
from .club_mesh_face_geometry import MeasuredMeshSpan, MeshFaceAxes
from .continuous_recording import read_payload
from .real_shot_marker_geometry_sidecar import (
    club_board_for_marker_review,
    marker_sidecar_matches_profile,
)
from .real_shot_multiview_calibration import _club_recording_candidate
from .recorded_face_datum_landmarks import _review_observed_landmarks
from .recording_observations import decode_recorded_luma

# Both private entry points are used within the same calibration workflow.
# pylint: disable=protected-access

FACE_AXIS_IDS = ("centre", "toe", "top")
FIT_IDS = tuple(f"surface-{index}" for index in range(1, 9))
CHECK_IDS = tuple(f"check-{index}" for index in range(1, 5))
EDGE_IDS = tuple(f"edge-{index}" for index in range(1, 5))
SCALE_IDS = ("span-start", "span-end")
SURFACE_REVIEW_LANDMARK_IDS = FACE_AXIS_IDS + FIT_IDS + CHECK_IDS + EDGE_IDS + SCALE_IDS
_REVIEW_LIMIT_MM = .75


def _visible_outward(points, camera_centres):
    origin = np.asarray(points["centre"], dtype=float)
    view = np.asarray(camera_centres) - origin
    lengths = np.linalg.norm(view, axis=1)
    if np.min(lengths) <= 1:
        raise ValueError("The original views do not resolve the visible striking side")
    directions = view / lengths[:, None]
    witness = directions.mean(axis=0)
    if np.linalg.norm(witness) < .75 or np.any(directions @ witness < .45):
        raise ValueError("Use fitting views on the same visible striking side")
    # Directional witness only; never use the sightline as the fitted normal.
    return tuple(origin + 20 * witness)


def _surface_evidence(data, recording_id, points, camera_centres):
    model, hand = data.get("surface"), data.get("face_handedness")
    if model not in ("planar", "curved") or hand not in ("left", "right"):
        raise ValueError("Choose planar or curved surface and the actual club hand")
    if data.get("strike_side_confirmed") is not True:
        raise ValueError("Confirm that the original fitting views show the striking side")
    scale = data.get("scale_check")
    if not isinstance(scale, dict) or set(scale) != {"measured_mm", "confirmed_independent"}:
        raise ValueError("Enter an independent physical check span")
    measured = scale["measured_mm"]
    if scale["confirmed_independent"] is not True or not (
        type(measured) in (int, float) and isfinite(measured) and 8 <= measured <= 500
    ):
        raise ValueError("Confirm a separately measured 8–500 mm check span, not the board pitch")
    axes = MeshFaceAxes(*(points[name] for name in FACE_AXIS_IDS),
                        _visible_outward(points, camera_centres), hand)
    return BoardFaceEvidence(
        recording_id, "surface-fit-points", "separate-physical-check-points", "separate-scale-span",
        axes, *(tuple(points[name] for name in group) for group in (FIT_IDS, CHECK_IDS, EDGE_IDS)),
        MeasuredMeshSpan(tuple(points[name] for name in SCALE_IDS), float(measured)),
        model, _REVIEW_LIMIT_MM,
    )


def _matching_board_views(marker_evidence, surface_evidence):
    keys = ("fit_images", "validation_images")
    declared = {row["index"]: key for key in keys for row in marker_evidence[key]}
    matched = {}
    for key, minimum in zip(keys, (3, 2), strict=True):
        marker_frames = {row["index"]: row for row in marker_evidence[key]}
        common = []
        for face_frame in surface_evidence[key]:
            index = face_frame["index"]
            if index not in declared:
                continue
            if declared[index] != key:
                raise ValueError("Shared board frames must keep the same fitting or check role")
            marker_frame = marker_frames[index]
            order = marker_frame.get("ordered_board_pixels_sha256")
            if not isinstance(order, str) or not fullmatch(r"[a-f0-9]{64}", order):
                raise ValueError(
                    "Review the saved marker views again to record their board orientation"
                )
            if (marker_frame["sha256"] != face_frame["sha256"]
                    or order != face_frame["ordered_board_pixels_sha256"]):
                raise ValueError(
                    "The marker and surface reviews disagree on frame or checkerboard orientation"
                )
            common.append(index)
        if len(common) < minimum:
            raise ValueError(
                "Use at least three matching fitting and two matching check board views"
            )
        matched[key] = common
    return matched


def _named_club_reference(binding, raw):
    if not isinstance(binding, dict) or set(binding) != {
        "player_id", "club_id", "profile", "marker_review", "confirmed_same_assembly",
    } or binding["confirmed_same_assembly"] is not True:
        raise ValueError("Confirm the saved club is the same physical club and rigid assembly")
    player, club = binding["player_id"], binding["club_id"]
    profile, sidecar = binding["profile"], binding["marker_review"]
    if player == "guest" or not marker_sidecar_matches_profile(
        sidecar, profile, player_id=player, club_id=club,
    ):
        raise ValueError(
            "The saved club marker review no longer matches its player, optics or reference"
        )
    if (sidecar.get("recording_id") != raw["recording_id"]
            or sidecar["camera_identity"] != raw["camera_identity"]
            or sidecar["mode"] != raw["mode"]
            or sidecar["optics_file_sha256"] != raw["optics_candidate_file_sha256"]):
        raise ValueError(
            "Use the original club clip, native camera mode and exact optics from the marker review"
        )
    return player, club, profile, sidecar


def _named_club_board(data, manifest):
    board, _ = _club_recording_candidate(data, manifest)
    optics = data.get("optics_candidate_json")
    _, _, profile, sidecar = _named_club_reference(data.get("named_club_review"), {
        "recording_id": manifest["id"], "camera_identity": manifest["identity"]["opened"],
        "mode": manifest["mode"], "optics_candidate_file_sha256": sha256(optics.encode()).hexdigest(),
    })
    declared = club_board_for_marker_review(sidecar, profile)
    if "club_board_square_size_mm" not in data:
        data = {**data, "club_board_square_size_mm": declared["square_size_mm"]}
        board, _ = _club_recording_candidate(data, manifest)
    if asdict(board) != declared:
        raise ValueError("Use the same club checkerboard scale as the saved marker review")
    return data, sidecar, declared


def _review_named_club_face(binding, raw, evidence):
    player, club, profile, sidecar = _named_club_reference(binding, raw)
    if raw["club_board"] != club_board_for_marker_review(sidecar, profile):
        raise ValueError("Use the same club checkerboard scale as the saved marker review")
    shared = _matching_board_views(sidecar, raw)
    reviewed = review_board_face_datum(
        sidecar, profile, evidence, player_id=player, club_id=club,
    )
    return {
        "player_id": player, "club_id": club,
        "shared_fit_indexes": shared["fit_images"],
        "shared_check_indexes": shared["validation_images"],
        "anatomical_marker_positions": reviewed["anatomical_marker_positions"],
        "metric_impact_ready": False,
        "physically_validated": False,
    }


def _pick_review_frames(stream, recording_frames, receipts, count, seen, *, include_board_receipts):
    native_mode, entries = recording_frames
    picks = []
    for row in sorted(receipts, key=lambda receipt: receipt["index"]):
        order = row.get("ordered_board_pixels_sha256")
        if not isinstance(order, str) or not fullmatch(r"[a-f0-9]{64}", order):
            continue
        entry = entries.get(row["index"])
        if not entry or row["sha256"] != entry["sha256"]:
            raise ValueError("A saved marker review frame does not match the original recording")
        luma = decode_recorded_luma(read_payload(stream, entry), native_mode)
        digest = sha256(luma.tobytes()).digest()
        if digest in seen:
            continue
        seen.add(digest)
        selection = {"index": row["index"], "frame_sha256": row["sha256"]}
        if include_board_receipts:
            selection["ordered_board_pixels_sha256"] = order
        picks.append(selection)
        if len(picks) == count:
            return picks
    raise ValueError(
        "Not enough distinct original marker views with saved board orientation. "
        "Review the marker views again using this clip."
    )


def suggest_named_club_face_views(stream, manifest, data):
    """Reuse original review receipts for navigation, never annotations or confirmations."""
    if manifest.get("state") != "complete" or manifest.get("source") not in (
        "native_camera_diagnostic", "synthetic_camera_setup_fixture",
    ):
        raise ValueError("Use a finalized original local board-and-club recording")
    with_receipts = data.get("include_board_receipts", False)
    if not isinstance(with_receipts, bool):
        raise ValueError("Board receipt option must be boolean")
    _, sidecar, club_board = _named_club_board(data, manifest)
    frames = manifest["mode"], {entry["index"]: entry for entry in manifest["frames"]}
    seen = set()
    return {
        **({"club_board": club_board} if with_receipts else {}),
        "fit_views": _pick_review_frames(
            stream, frames, sidecar["fit_images"], 3, seen, include_board_receipts=with_receipts,
        ),
        "validation_views": _pick_review_frames(
            stream, frames, sidecar["validation_images"], 2, seen, include_board_receipts=with_receipts,
        ),
    }


def review_recorded_club_surface(stream, manifest, data):
    """Triangulate separately identified roles, then evaluate an unregistered surface."""
    requested = data.get("landmark_ids")
    if not isinstance(requested, list) or requested != list(SURFACE_REVIEW_LANDMARK_IDS):
        raise ValueError("Missing axis, fit, independent check, outline or scale observations")
    if "named_club_review" in data:
        data, _, _ = _named_club_board(data, manifest)
    raw, fitting_cameras = _review_observed_landmarks(
        stream, manifest, data, max_landmarks=len(SURFACE_REVIEW_LANDMARK_IDS),
        max_points=len(SURFACE_REVIEW_LANDMARK_IDS), require_distinct_luminance=True,
    )
    points = {row["label"]: tuple(row["xyz_board_mm"]) for row in raw["landmarks"]}
    locations = np.asarray(list(points.values()))
    for index, point in enumerate(locations):
        if np.any(np.linalg.norm(locations[:index] - point, axis=1) <= 2 * _REVIEW_LIMIT_MM):
            raise ValueError("Use separate physical locations for fit, check, axes, edge and scale")
    evidence = _surface_evidence(data, raw["recording_id"], points, fitting_cameras)
    _check_data(evidence, raw)
    surface, outline = review_board_face_surface(evidence)
    transform = surface.model_to_face_after_scaling
    groups = {
        "outline_xy": evidence.perimeter, "fit_xy": evidence.fit, "check_xy": evidence.held_out,
    }
    preview = {}
    for key, group in groups.items():
        xy = transform.apply(group)[:, :2]
        if evidence.axes.face_handedness == "right":
            xy[:, 0] *= -1
        preview[key] = xy.tolist()
    profile_review = {}
    if "named_club_review" in data:
        profile_review["named_club_face_review"] = _review_named_club_face(
            data["named_club_review"], raw, evidence,
        )
    return {
        "schema": "openflight-recorded-club-surface-review-v1",
        "recording_id": raw["recording_id"],
        "camera_identity": raw["camera_identity"],
        "mode": raw["mode"],
        "optics_candidate_file_sha256": raw["optics_candidate_file_sha256"],
        "club_board": raw["club_board"],
        "fit_images": raw["fit_images"],
        "validation_images": raw["validation_images"],
        "surface": surface.surface,
        "max_landmark_check_error_px": max(
            row["evidence"]["held_out_max_error_px"] for row in raw["landmarks"]
        ),
        "scale_check_error_mm": surface.scale_check_error_mm,
        "surface_fit_rms_mm": surface.fit_rms_mm,
        "independent_surface_check_max_error_mm": surface.held_out_max_error_mm,
        "outline_review": outline,
        "review_preview": preview,
        **profile_review,
        "bulge_radius_mm": surface.bulge_radius_mm,
        "roll_radius_mm": surface.roll_radius_mm,
        "physical_fit_point_ids": list(FIT_IDS),
        "physical_check_point_ids": list(CHECK_IDS),
        "measured_scale_point_ids": list(SCALE_IDS),
        "metric_impact_ready": False,
        "physically_validated": False,
    }
