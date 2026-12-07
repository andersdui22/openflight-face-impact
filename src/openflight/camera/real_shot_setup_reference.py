"""Generate an uncalibrated club marker reference from steady setup frames."""

import json
from base64 import b64encode
from hashlib import sha256
from itertools import combinations

import cv2 as cv
import numpy as np

from .checkerboard_calibration import Checkerboard, CheckerboardCalibration
from .continuous_recording import read_payload
from .experimental_face_markers import (
    UnlabelledFaceMarkers,
    associate_markers_with_reference,
    extract_offline_marker_components,
)
from .real_shot_marker_profile import marker_profile
from .real_shot_tracking import _shot_ball
from .recording_observations import decode_recorded_luma

# OpenCV members are supplied by the native extension.
# pylint: disable=no-member


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _setup_components(image, threshold):
    height, width = image.shape
    x, y = width // 8, height // 8
    crop = image[y:height - y, x:width - x]
    shapes = extract_offline_marker_components(
        crop, threshold=threshold, min_area_px=4, max_area_px=80
    )
    ball, _ = _shot_ball(image, 220, 200)
    if ball is not None:
        shapes = [
            shape for shape in shapes
            if np.hypot(shape.weighted_centroid_px[0] + x - ball["x"],
                        shape.weighted_centroid_px[1] + y - ball["y"]) > ball["radius"] + 4
        ]
    return shapes, x, y


def _detect(image, threshold):
    shapes, x, y = _setup_components(image, threshold)
    if len(shapes) not in (4, 5):
        raise ValueError(f"Expected 4 or 5 isolated dots in the guide area; found {len(shapes)}")
    if any(max(shape.bounds_px[2:]) > 15 or shape.local_contrast < 25 for shape in shapes):
        raise ValueError("A reflection is too broad or faint. Hold only the club steady in view.")
    measured = [(cx + x, cy + y) for cx, cy in (shape.weighted_centroid_px for shape in shapes)]
    return np.asarray(sorted(measured, key=lambda point: (point[1], point[0])))


def setup_preview(frame, data):
    """Image and candidates from one delivered frame; never a stable identification."""
    threshold = data.get("marker_threshold", 100)
    if not _is_int(threshold) or not 1 <= threshold <= 254:
        raise ValueError("Marker threshold must be between 1 and 254")
    image = frame.image
    height, width = image.shape
    shapes, x, y = _setup_components(image, threshold)
    ordered = sorted(shapes, key=lambda shape: shape.weighted_centroid_px[::-1])
    points = []
    for shape in ordered[:32]:
        cx, cy = shape.weighted_centroid_px
        points.append({"x": float(cx + x), "y": float(cy + y),
                       "clear": bool(max(shape.bounds_px[2:]) <= 15 and shape.local_contrast >= 25)})
    if width > 800:
        image = cv.resize(image, (800, max(1, round(height * 800 / width))), interpolation=cv.INTER_AREA)
    encoded, buffer = cv.imencode(".jpg", image, [cv.IMWRITE_JPEG_QUALITY, 85])
    if not encoded:
        raise ValueError("Live club frame could not be displayed")
    return {"width": width, "height": height, "count": len(shapes), "points": points,
            "jpeg_base64": b64encode(buffer).decode("ascii")}


def _template_geometry(reference):
    names = [f"M{i+1}" for i in range(len(reference))]
    distances = [
        {
            "ids": [names[i], names[j]],
            "distance_px": float(np.linalg.norm(reference[j] - reference[i])),
        }
        for i, j in combinations(range(len(reference)), 2)
    ]
    angles = []
    for i, vertex in enumerate(reference):
        for j, k in combinations((n for n in range(len(reference)) if n != i), 2):
            a, b = reference[j] - vertex, reference[k] - vertex
            cosine = np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))
            angles.append({
                "ids": [names[j], names[i], names[k]],
                "angle_deg": float(np.degrees(np.arccos(np.clip(cosine, -1, 1)))),
            })
    return distances, angles


def detect_setup_reference(images, threshold):
    """Anchor only measured pixels; compare exactly three independently supplied frames."""
    if len(images) != 3 or len({im.tobytes() for im in images}) != 3:
        raise ValueError("Select three distinct setup frames with the club held steady")
    reference = _detect(images[0], threshold)
    marker_profile({"club": "setup", "reference_px": reference.tolist()}, images[0].shape[::-1])
    residuals = []
    for image in images[1:]:
        if image.shape != images[0].shape:
            raise ValueError("Setup frames must share the same camera mode")
        points = _detect(image, threshold)
        matched = associate_markers_with_reference(
            UnlabelledFaceMarkers(points, image.shape), reference,
            max_distance_px=12, min_assignment_margin_px=3,
        )
        displacement = matched - reference
        centered = displacement - displacement.mean(axis=0)
        residual = float(np.sqrt(np.mean(np.sum(centered**2, axis=1))))
        if residual > 2.0:
            raise ValueError("The dot pattern changed between setup frames. Hold the club steady.")
        residuals.append(residual)
    distances, angles = _template_geometry(reference)
    return {
        "reference_px": reference.tolist(), "count": len(reference),
        "distances": distances, "angles": angles, "max_consistency_rms_px": max(residuals),
        "evidence_class": "observed_2d_setup", "physically_validated": False,
    }


def live_setup_reference(frames, data):
    """Use only the newest short window, measuring distinct delivered images."""
    from .real_shot_profile_recognition import recognize_profile

    threshold = data.get("marker_threshold", 100)
    if not _is_int(threshold) or not 1 <= threshold <= 254:
        raise ValueError("Marker threshold must be between 1 and 254")
    pixels, seen = [], set()
    newer_sequence = None
    have_newer_frame = False
    for frame in reversed(frames):
        sample = frame.driver_sample or {}
        sequence = sample.get("delivery_sequence")
        if (sample.get("discontinuity") or
                (sequence is not None and (not _is_int(sequence) or sequence <= 0))):
            break
        if have_newer_frame:
            if (sequence is None) != (newer_sequence is None):
                break
            if sequence is not None and newer_sequence != sequence + 1:
                break
        newer_sequence = sequence
        have_newer_frame = True
        digest = sha256(frame.image.tobytes()).digest()
        if digest not in seen:
            pixels.append(frame.image)
            seen.add(digest)
        if len(pixels) == 3:
            break
    result = detect_setup_reference(pixels, threshold)
    if "profiles" in data:
        profiles = data["profiles"]
        if not isinstance(profiles, list) or not 1 <= len(profiles) <= 24:
            raise ValueError("Select up to 24 compatible profiles for recognition")
        result["recognition"] = recognize_profile(result["reference_px"], profiles)
    return result


def _continuous_recorded_pair(earlier, later):
    first, second = (row.get("driver_sample") or {} for row in (earlier, later))
    low, high = (row.get("delivery_sequence") for row in (first, second))
    if second.get("discontinuity"):
        return False
    if low is None and high is None:
        return True
    return _is_int(low) and _is_int(high) and low > 0 and high == low + 1


def _reference_neighbors(frames, index):
    nearby = [i for i in range(index - 6, index + 7) if i in frames]
    if not any(frames[i].get("driver_sample") for i in nearby):
        return nearby
    connected = [index]
    for step in (-1, 1):
        for distance in range(1, 7):
            current = index + step * distance
            previous = current - step
            if current not in frames:
                break
            earlier, later = sorted((current, previous))
            if not _continuous_recorded_pair(frames[earlier], frames[later]):
                break
            connected.append(current)
    return connected


def setup_reference_from_recording(stream, manifest, data):
    """Read the selected frame and its two closest distinct neighbors."""
    index, threshold = data.get("index"), data.get("marker_threshold", 100)
    frames = {entry["index"]: entry for entry in manifest["frames"]}
    if not _is_int(index) or index not in frames:
        raise ValueError("Select a setup frame in the recording")
    if not _is_int(threshold) or not 1 <= threshold <= 254:
        raise ValueError("Marker threshold must be between 1 and 254")
    candidates = _reference_neighbors(frames, index)
    chosen, images = [], []
    seen_payloads, seen_luma = set(), set()
    for i in sorted(candidates, key=lambda current: (abs(current - index), current)):
        entry = frames[i]
        if entry["sha256"] in seen_payloads:
            continue
        seen_payloads.add(entry["sha256"])
        image = decode_recorded_luma(read_payload(stream, entry), manifest["mode"])
        luma = sha256(np.ascontiguousarray(image)).digest()
        if luma in seen_luma:
            continue
        seen_luma.add(luma)
        chosen.append(entry)
        images.append(image)
        if len(chosen) == 3:
            break
    result = {
        **detect_setup_reference(images, threshold),
        "frame_indexes": [entry["index"] for entry in chosen],
        "frame_sha256": [entry["sha256"] for entry in chosen],
    }
    if "scale_calibration_json" in data:
        result["planar_scale"] = _planar_scale(stream, manifest, data, frames, result)
    return result


def _planar_scale(stream, manifest, data, frames, result):
    from .real_shot_planar_scale import project_planar_marker_reference

    if data.get("reference_is_coplanar") is not True:
        raise ValueError("Confirm board and dot coplanarity; never use this for a curved face")
    raw, board_index = data["scale_calibration_json"], data.get("scale_board_index")
    if not isinstance(raw, str) or not 1 <= len(raw) <= 64 * 1024:
        raise ValueError("Choose an optics candidate file up to 64 KiB")
    if (not _is_int(board_index) or board_index not in frames
            or board_index in result["frame_indexes"]):
        raise ValueError("Choose a separate checkerboard frame in this recording")
    candidate = json.loads(raw)
    mode = manifest["mode"]
    if (not isinstance(candidate, dict) or candidate.get("camera_identity") is None
            or candidate.get("camera_identity") != manifest["identity"]["opened"]
            or candidate.get("mode") != mode
            or candidate.get("schema") != "openflight-real-shot-calibration-candidate-v1"):
        raise ValueError("Optics candidate needs the same camera and native mode")
    board = Checkerboard(**candidate["board"])
    if not 3 <= board.columns <= 20 or not 3 <= board.rows <= 20:
        raise ValueError("Invalid checkerboard corner counts")
    optics = candidate["optics"]
    calibration = CheckerboardCalibration(
        (mode["width"], mode["height"]), np.asarray(optics["camera_matrix"]),
        np.asarray(optics["distortion"]), optics["fit_rms_px"], tuple(optics["held_out_rms_px"]),
    )
    entry = frames[board_index]
    image = decode_recorded_luma(read_payload(stream, entry), mode)
    found, corners = cv.findChessboardCornersSB(image, (board.columns, board.rows))
    if not found:
        raise ValueError("No complete checkerboard in the chosen frame")
    origin = board.object_points()[:, :2]
    pixels = corners.reshape(-1, 2)
    row, col = np.divmod(np.arange(len(origin)), board.columns)
    inside = (row != 0) & (row != board.rows - 1) & (col != 0) & (col != board.columns - 1)
    held_out = inside & ((row + col) % 2 == 0)
    return {
        **project_planar_marker_reference(
            calibration, result["reference_px"],
            fit_pixels_px=pixels[~held_out], fit_board_mm=origin[~held_out],
            validation_pixels_px=pixels[held_out], validation_board_mm=origin[held_out],
        ),
        "board_frame_index": board_index, "board_frame_sha256": entry["sha256"],
        "face_origin_known": False,
    }
