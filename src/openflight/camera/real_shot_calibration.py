"""Build an unvalidated, recording-bound calibration candidate for the real-shot workflow."""

from hashlib import sha256
import json

import cv2 as cv
import numpy as np

from .checkerboard_calibration import (
    Checkerboard, MIN_FIT_VIEWS, MIN_VALIDATION_VIEWS, calibrate_checkerboard,
)
from .continuous_recording import read_payload
from .recording_observations import decode_recorded_luma

# OpenCV functions are supplied by the native extension.
# pylint: disable=no-member


def _is_integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _selected_frames(data, manifest):
    entries = {entry["index"]: entry for entry in manifest["frames"]}
    groups = []
    for key, minimum in (("fit_frames", MIN_FIT_VIEWS),
                         ("validation_frames", MIN_VALIDATION_VIEWS)):
        indices = data.get(key)
        if not isinstance(indices, list) or not minimum <= len(indices) <= 24 or any(
            not _is_integer(index) or index not in entries for index in indices
        ):
            raise ValueError(f"{key} requires {minimum} to 24 existing frame indexes")
        groups.append([entries[index] for index in indices])
    hashes = [entry["sha256"] for group in groups for entry in group]
    if len(set(hashes)) != len(hashes):
        raise ValueError("Checkerboard views must not repeat within or across splits")
    return groups


def _board(data):
    columns, rows, mm = (data.get(key) for key in ("columns", "rows", "square_size_mm"))
    if not all(_is_integer(n) and 3 <= n <= 20 for n in (columns, rows)):
        raise ValueError("Enter 3–20 inner corners per axis")
    if not isinstance(mm, (int, float)) or isinstance(mm, bool) or not 0.1 <= mm <= 250:
        raise ValueError("Enter a measured checkerboard square size in mm")
    return Checkerboard(columns, rows, mm)


def _geometry(data):
    if data is None:
        return None
    if not isinstance(data, dict) or set(data) != {"marker_xy_mm", "face_outline_xy_mm"}:
        raise ValueError("Use measured marker_xy_mm and face_outline_xy_mm coordinate arrays")
    result = {}
    for key, low, high in (("marker_xy_mm", 4, 5), ("face_outline_xy_mm", 3, 32)):
        rows = data[key]
        if (not isinstance(rows, list) or not low <= len(rows) <= high or any(
            not isinstance(row, list) or len(row) != 2 or any(
                type(value) not in (int, float) or not -500 <= value <= 500
                for value in row
            ) for row in rows
        )):
            raise ValueError(f"{key} requires {low}–{high} finite XY pairs in measured millimetres")
        pixels = np.asarray(rows, np.float32)
        hull = cv.convexHull(pixels)
        if (len(np.unique(pixels, axis=0)) != len(pixels) or cv.contourArea(hull) < 1
                or key == "marker_xy_mm" and len(hull) < 4):
            raise ValueError(f"{key} must form a nondegenerate convex pattern")
        if key == "face_outline_xy_mm" and not cv.isContourConvex(pixels):
            raise ValueError("List face outline points in perimeter order")
        result[key] = rows
    return {
        **result, "reference_axes": "+X toe, +Y crown, +Z outward; origin chosen on the face",
        "evidence_class": "operator_supplied_measured_planar_candidate",
        "image_marker_binding_verified": False,
    }


def fit_recording_calibration(stream, manifest, data):
    """Fit intrinsics against separate held-out images and package measured geometry."""
    identity = manifest.get("identity", {})
    if (manifest.get("source") != "native_camera_diagnostic"
            or identity.get("status") != "handle_match"
            or identity.get("backend") != "media_foundation"
            or not identity.get("opened")
            or identity.get("opened") != identity.get("selected")):
        raise ValueError("Select a physical Media Foundation checkerboard recording")
    board = _board(data)
    geometry = _geometry(data.get("geometry"))
    entries = _selected_frames(data, manifest)
    mode = manifest["mode"]
    if not 80 <= mode["width"] <= 1920 or not 80 <= mode["height"] <= 1200:
        raise ValueError("Checkerboard calibration requires images between 80×80 and 1920×1200")
    fit, validation = [
        [decode_recorded_luma(read_payload(stream, entry), mode) for entry in group]
        for group in entries
    ]
    calibration = calibrate_checkerboard(board, fit, validation, max_validation_rms_px=1.0)
    candidate = {
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "physically_validated": False,
        "recording_id": manifest["id"],
        "camera_identity": identity["opened"], "mode": mode,
        "board": {
            "columns": board.columns, "rows": board.rows, "square_size_mm": board.square_size_mm,
        },
        "fit_images": [{"index": e["index"], "sha256": e["sha256"]} for e in entries[0]],
        "validation_images": [{"index": e["index"], "sha256": e["sha256"]} for e in entries[1]],
        "optics": {
            "camera_matrix": calibration.camera_matrix.tolist(),
            "distortion": calibration.distortion.tolist(),
            "fit_rms_px": calibration.fit_rms_px,
            "held_out_rms_px": list(calibration.validation_rms_px),
        },
        "geometry": geometry,
        "metric_impact_ready": False,
    }
    serialized = json.dumps(candidate, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return {**candidate, "candidate_sha256": sha256(serialized.encode()).hexdigest()}

def club_candidate_metadata(raw, identity, mode, marker_count):
    """Bind the saved camera/geometry candidate to a compatible named club profile."""
    if not isinstance(raw, str) or not 1 <= len(raw) <= 64 * 1024:
        raise ValueError("Choose a calibration candidate JSON file up to 64 KiB")
    candidate = json.loads(raw)
    if (not isinstance(candidate, dict)
            or candidate.get("schema") != "openflight-real-shot-calibration-candidate-v1"
            or candidate.get("camera_identity") != identity or candidate.get("mode") != mode):
        raise ValueError("Calibration candidate needs the same camera and native mode")
    geometry = candidate.get("geometry")
    if geometry is not None:
        if not isinstance(geometry, dict):
            raise ValueError("Invalid measured club geometry")
        geometry = _geometry({
            key: geometry.get(key) for key in ("marker_xy_mm", "face_outline_xy_mm")
        })
        if len(geometry["marker_xy_mm"]) != marker_count:
            raise ValueError("Measured geometry and image reference must use the same dot count")
    return {
        "file_sha256": sha256(raw.encode()).hexdigest(),
        "has_measured_geometry": geometry is not None,
        "physically_validated": False,
    }
