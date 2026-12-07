"""Bind review-only board-local geometry without changing a real-shot profile."""

from copy import deepcopy
from hashlib import sha256
from json import dumps, loads
from math import isfinite
from re import fullmatch
from sys import float_info

import numpy as np

from .calibrated_rays import _validate_optics
from .real_shot_calibration import _board, club_candidate_metadata
from .real_shot_marker_profile import marker_profile
from .real_shot_multiview_calibration import _recording_candidate
from .windows_media_foundation import validated_mode

_SCHEMA = "openflight-club-marker-geometry-review-v1"
_CANDIDATE_SCHEMA = "openflight-real-shot-multiview-marker-candidate-v1"
_COORDINATES = "checkerboard_local_xyz_mm"
_REVIEW_FLAGS = {
    "tracking_geometry_ready": False, "metric_impact_ready": False, "physically_validated": False,
}


def _bounded_name(value):
    return isinstance(value, str) and 1 <= len(value) <= 128 and bool(value.strip())


def _number_in(value, low, high):
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool)
        and low <= value <= high and isfinite(value)
    )


def _sha(value):
    return isinstance(value, str) and fullmatch(r"[a-f0-9]{64}", value) is not None


def _native_mode(mode):
    normalized = validated_mode(mode).settings()
    if mode != normalized:
        raise ValueError("Use the complete exact native camera mode")
    return normalized


def _binding(profile, player_id, club_id):
    if not all(map(_bounded_name, (player_id, club_id))) or not isinstance(profile, dict):
        raise ValueError("Select a named player and club profile")
    identity, mode = profile.get("camera_identity"), profile.get("mode")
    if not isinstance(identity, str) or not identity.strip():
        raise ValueError("A camera identity is required")
    mode = _native_mode(mode)
    reference = marker_profile(profile, (mode["width"], mode["height"]))["reference_px"]
    raw_optics = profile.get("calibration_json")
    optics = club_candidate_metadata(raw_optics, identity, mode, len(reference))
    _native_mode(loads(raw_optics).get("mode"))
    # Integer/float spelling and negative zero must not make the same point stale.
    canonical = [[float(value) or 0.0 for value in point] for point in reference]
    fingerprint = sha256(dumps(canonical, separators=(",", ":")).encode()).hexdigest()
    return {
        "player_id": player_id,
        "club_id": club_id,
        "camera_identity": identity,
        "mode": deepcopy(mode),
        "optics_file_sha256": optics["file_sha256"],
        "reference_px_sha256": fingerprint,
        "marker_count": len(reference),
    }


def _split(records, *, minimum):
    if not isinstance(records, list) or not minimum <= len(records) <= 24:
        raise ValueError("Candidate needs distinct fit and independent held-out frame records")
    mapped = {}
    for frame in records:
        if not isinstance(frame, dict):
            raise ValueError("Candidate frame provenance is invalid")
        index, digest = frame.get("index"), frame.get("sha256")
        if (not isinstance(index, int) or isinstance(index, bool)
                or index < 0 or not _sha(digest) or str(index) in mapped):
            raise ValueError("Candidate frame provenance is invalid")
        mapped[str(index)] = digest
    return mapped


def _candidate_provenance(candidate):
    fit = _split(candidate.get("fit_images"), minimum=3)
    heldout = _split(candidate.get("validation_images"), minimum=2)
    hashes = [*fit.values(), *heldout.values()]
    if fit.keys() & heldout.keys() or len(set(hashes)) != len(hashes):
        raise ValueError("Fit and held-out frame indexes and payload hashes must be disjoint")
    return fit, heldout


def _check_board_quality(geometry, expected):
    records = geometry.get("board_view_rms_px")
    if not isinstance(records, list) or len(records) != len(expected):
        raise ValueError("Candidate needs a checked checkerboard pose for every declared view")
    seen = set()
    for item in records:
        if not isinstance(item, list) or len(item) != 2:
            raise ValueError("Candidate checkerboard quality must list view IDs and RMS scores")
        key, rms = item
        if (not isinstance(key, str) or key not in expected
                or key in seen or not _number_in(rms, 0, 1.0)):
            raise ValueError("Candidate checkerboard pose evidence is inconsistent")
        seen.add(key)


def _labels(geometry, association, marker_count):
    ids = geometry.get("marker_ids")
    if (not isinstance(ids, list) or len(ids) != marker_count
            or not all(map(_bounded_name, ids)) or len(set(ids)) != marker_count):
        raise ValueError("Candidate and image reference must have the same number of unique IDs")
    if (not isinstance(association, (list, tuple)) or len(association) != marker_count
            or not all(map(_bounded_name, association)) or set(ids) != set(association)):
        raise ValueError("Select each candidate ID exactly once, in existing reference pixel order")
    return ids


def _quality_records(geometry, ids, fit, heldout):
    quality = geometry.get("marker_quality")
    if not isinstance(quality, list) or len(quality) != len(ids):
        raise ValueError("Candidate needs checked reprojection evidence for each marker")
    indexed = {}
    for label, entry in zip(ids, quality):
        if not isinstance(entry, dict) or label != entry.get("marker_id"):
            raise ValueError("Marker evidence is not aligned with the candidate IDs")
        first, second = entry.get("fit_view_ids"), entry.get("held_out_view_ids")
        _check_subset(first, fit, 3)
        _check_subset(second, heldout, 2)
        if not all((
            _number_in(entry.get("fit_max_error_px"), 0, 2.0),
            _number_in(entry.get("held_out_max_error_px"), 0, 2.0),
            _number_in(entry.get("max_ray_angle_deg"), 5, 90),
        )):
            raise ValueError("Candidate marker residuals or parallax exceed checked limits")
        indexed[label] = {
            "held_out_max_error_px": entry["held_out_max_error_px"],
            "held_out_view_count": len(second),
            "fit_view_count": len(first),
        }
    return indexed


def _check_subset(records, source, minimum):
    if (not isinstance(records, list) or len(records) < minimum
            or any(not isinstance(key, str) or key not in source for key in records)
            or len(set(records)) != len(records)):
        raise ValueError(
            "Marker must have distinct observations in the declared fit and held-out split"
        )


def _coordinates(geometry, ids):
    points = geometry.get("marker_xyz_board_mm")
    if (not isinstance(points, list) or len(points) != len(ids)
            or any(not isinstance(row, list) or len(row) != 3 or any(
                not _number_in(value, -float_info.max, float_info.max) for value in row
            ) for row in points)):
        raise ValueError("Candidate must supply finite triples in checkerboard coordinates")
    coords = np.asarray(points, dtype=float)
    if len(np.unique(coords, axis=0)) != len(ids):
        raise ValueError("Candidate contains coincident marker locations")
    return dict(zip(ids, points))


def _candidate_json(raw):
    if not isinstance(raw, str) or not 1 <= len(raw.encode()) <= 64 * 1024:
        raise ValueError("Choose a multiview candidate JSON file up to 64 KiB")
    candidate = loads(raw)
    if (not isinstance(candidate, dict) or candidate.get("schema") != _CANDIDATE_SCHEMA
            or candidate.get("coordinate_system") != _COORDINATES
            or candidate.get("evidence_class") != "candidate_from_operator_annotated_views"
            or not _bounded_name(candidate.get("recording_id"))
    ):
        raise ValueError("Choose an operator-annotated checkerboard geometry candidate")
    if any(candidate.get(key) is not False for key in (
        "metric_impact_ready", "physically_validated", "face_origin_known", "face_surface_known",
    )):
        raise ValueError(
            "A board-coordinate candidate must not assert physical or impact readiness"
        )
    return candidate


def _club_board_receipt(value, optics_board):
    legacy = {"columns": optics_board.columns, "rows": optics_board.rows,
              "square_size_mm": optics_board.square_size_mm}
    if not isinstance(value, dict) or set(value) != set(legacy):
        raise ValueError("Invalid measured club checkerboard dimensions")
    board = _board(value)
    if (board.columns, board.rows) != (optics_board.columns, optics_board.rows):
        raise ValueError("Club checkerboard inner corners must match the recorded board")
    return {"columns": board.columns, "rows": board.rows, "square_size_mm": board.square_size_mm}


def club_board_for_marker_review(sidecar, profile):
    """Legacy marker reviews used the board geometry from the saved optics."""
    board = _board(loads(profile["calibration_json"])["board"])
    legacy = {"columns": board.columns, "rows": board.rows, "square_size_mm": board.square_size_mm}
    return _club_board_receipt(sidecar.get("club_board", legacy), board)


def build_review_only_marker_sidecar(
    profile, *, player_id, club_id, candidate_json, marker_ids_by_reference_index,
):
    """Validate a detached export and return separate metadata, without persisting.

    Imported scores and hashes retain provenance as supplied; this does not
    reopen or revalidate the original recorded frames. The ID mapping is the
    operator's selection, not an independent verification of correspondence.
    """
    binding = _binding(profile, player_id, club_id)
    candidate = _candidate_json(candidate_json)
    if (
        candidate.get("camera_identity") != binding["camera_identity"]
        or _native_mode(candidate.get("mode")) != binding["mode"]
        or candidate.get("optics_candidate_file_sha256") != binding["optics_file_sha256"]
    ):
        raise ValueError("Use the same camera, exact native mode and attached optics file bytes")
    optics_board, optics = _recording_candidate(profile["calibration_json"], {
        "id": candidate["recording_id"], "identity": {"opened": binding["camera_identity"]},
        "mode": binding["mode"],
    })
    board_receipt = (
        {"club_board": _club_board_receipt(candidate["club_board"], optics_board)}
        if "club_board" in candidate else {}
    )
    _validate_optics(optics)
    fit, heldout = _candidate_provenance(candidate)
    geometry = candidate.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("physically_validated") is not False:
        raise ValueError("No physically validated marker geometry is established")
    _check_board_quality(geometry, fit.keys() | heldout.keys())
    ids = _labels(geometry, marker_ids_by_reference_index, binding["marker_count"])
    quality = _quality_records(geometry, ids, fit, heldout)
    points = _coordinates(geometry, ids)
    return {
        "schema": _SCHEMA,
        **binding,
        **board_receipt,
        "candidate_file_sha256": sha256(candidate_json.encode()).hexdigest(),
        "recording_id": candidate["recording_id"],
        "coordinate_system": _COORDINATES,
        "association_source": "operator_selected_reference_pixel_order",
        "evidence_class": "detached_candidate_review_only",
        "fit_images": deepcopy(candidate["fit_images"]),
        "validation_images": deepcopy(candidate["validation_images"]),
        "markers_by_reference_index": [{
            "marker_id": label, "xyz_board_mm": points[label], **quality[label],
        } for label in marker_ids_by_reference_index],
        **_REVIEW_FLAGS,
    }


def marker_sidecar_matches_profile(sidecar, profile, *, player_id, club_id):
    """Return false for a stale attachment without mutating either input."""
    if (not isinstance(sidecar, dict) or sidecar.get("schema") != _SCHEMA
            or any(sidecar.get(key) is not value for key, value in _REVIEW_FLAGS.items())):
        return False
    try:
        binding = _binding(profile, player_id, club_id)
        _native_mode(sidecar.get("mode"))
        _candidate_provenance(sidecar)
        _check_saved_review(sidecar, binding["marker_count"])
        club_board_for_marker_review(sidecar, profile)
        return all(sidecar.get(key) == value for key, value in binding.items())
    except (KeyError, TypeError, ValueError):
        return False


def _check_saved_review(sidecar, marker_count):
    rows = sidecar.get("markers_by_reference_index")
    if (
        not isinstance(rows, list) or len(rows) != marker_count
        or any(not isinstance(row, dict) for row in rows)
        or not _sha(sidecar.get("candidate_file_sha256"))
    ):
        raise ValueError("Stored marker sidecar is incomplete")
    labels = [row.get("marker_id") for row in rows]
    points = [row.get("xyz_board_mm") for row in rows]
    if not all(map(_bounded_name, labels)) or len(set(labels)) != marker_count:
        raise ValueError("Stored marker sidecar contains invalid IDs")
    _coordinates({"marker_xyz_board_mm": points}, labels)
    for row in rows:
        if (not _number_in(row.get("held_out_max_error_px"), 0, 2.0)
                or not _number_in(row.get("held_out_view_count"), 2, 24)
                or not _number_in(row.get("fit_view_count"), 3, 24)):
            raise ValueError("Stored marker sidecar contains invalid quality metadata")
