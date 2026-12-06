"""Triangulate separately identified face landmarks from an original board/club clip."""

from dataclasses import asdict, dataclass
from hashlib import sha256

import cv2 as cv
import numpy as np

from .continuous_recording import read_payload
from .real_shot_multiview_calibration import (
    _annotation_group,
    _Evidence,
    _fit_marker,
    _recording_candidate,
    _register_views,
)
from .recording_observations import decode_recorded_luma

# OpenCV's native error class and the existing shared recording solver.
# pylint: disable=no-member,protected-access


@dataclass(frozen=True)
class _LandmarkEvidence:
    fit: list
    check: list
    fit_provenance: list
    check_provenance: list


def _track_split(stream, manifest, annotations, image_size, max_points):
    if not isinstance(annotations, dict) or set(annotations) != {"fit_views", "validation_views"}:
        raise ValueError("Provide separate fit and held-out face landmark annotations")
    frames = {entry["index"]: entry for entry in manifest["frames"]}
    evidence, seen = (image_size, frames), set()
    fit, fit_provenance = _annotation_group(
        annotations["fit_views"], minimum=3, evidence=evidence, stream=stream, seen=seen, max_points=max_points
    )
    check, check_provenance = _annotation_group(
        annotations["validation_views"], minimum=2, evidence=evidence, stream=stream, seen=seen, max_points=max_points
    )
    return _LandmarkEvidence(fit, check, fit_provenance, check_provenance)


def _landmark_ids(groups, requested, max_landmarks):
    if not isinstance(requested, list) or not 1 <= len(requested) <= max_landmarks or any(
        not isinstance(label, str) or not label.strip() or len(label) > 40 for label in requested
    ):
        raise ValueError(f"Select one to {max_landmarks} distinct named landmarks")
    if len(set(requested)) != len(requested):
        raise ValueError("Face landmark labels must be unique")
    observed = {label for view in (*groups.fit, *groups.check) for label in view.marker_pixels_px}
    if set(requested) != observed:
        raise ValueError("Annotations must match the selected face landmark labels")
    return requested


def review_recording_face_datum_landmarks(stream, manifest, data):
    """Derive board-space XYZ coordinates without inferring which pixel is the face centre.

    One view can contain part of the labelled landmark set. Each output
    requires three fitting and two independent manually reviewed views. The
    face still needs independent axes, physical scale and surface review.
    """
    result, _ = _review_observed_landmarks(stream, manifest, data, max_landmarks=16, max_points=5)
    return result


def _require_distinct_luminance(stream, manifest, groups):
    entries = {entry["index"]: entry for entry in manifest["frames"]}
    hashes = set()
    for row in (*groups.fit_provenance, *groups.check_provenance):
        payload = read_payload(stream, entries[row["index"]])
        image = decode_recorded_luma(payload, manifest["mode"])
        digest = sha256(image.tobytes()).digest()
        if digest in hashes:
            raise ValueError("Surface fitting and camera check views need distinct luminance images")
        hashes.add(digest)


def _review_observed_landmarks(
    stream, manifest, data, *, max_landmarks, max_points, require_distinct_luminance=False,
):
    if manifest.get("state") != "complete" or manifest.get("source") not in (
        "native_camera_diagnostic", "synthetic_camera_setup_fixture",
    ):
        raise ValueError("Use a finalized original local board-and-club recording")
    if data.get("rigid_board_attachment_confirmed") is not True:
        raise ValueError("Confirm that the checkerboard and striking face moved together")
    if data.get("visible_face_landmarks_confirmed") is not True:
        raise ValueError("Confirm the same observed face landmark in every reviewed view")
    raw_optics = data.get("optics_candidate_json")
    board, calibration = _recording_candidate(raw_optics, manifest)
    groups = _track_split(stream, manifest, data.get("annotations"), calibration.image_size, max_points)
    markers = _landmark_ids(groups, data.get("landmark_ids"), max_landmarks)
    if require_distinct_luminance:
        _require_distinct_luminance(stream, manifest, groups)
    evidence = _Evidence(calibration, board, 1.0, 2.0, 5.0)
    try:
        views = _register_views(cv, (*groups.fit, *groups.check), evidence)
        fit, check = views[:len(groups.fit)], views[len(groups.fit):]
        points = [_fit_marker(cv, marker_id, fit, check, evidence) for marker_id in markers]
    except (cv.error, np.linalg.LinAlgError) as error:
        raise ValueError("Face landmark geometry could not be resolved") from error
    for i, (point, _) in enumerate(points):
        if any(np.linalg.norm(point - earlier) <= 1e-6 for earlier, _ in points[:i]):
            raise ValueError("Selected face landmarks resolve to duplicate board coordinates")
    result = {
        "schema": "openflight-recorded-face-landmarks-review-v1",
        "recording_id": manifest["id"],
        "camera_identity": manifest["identity"]["opened"],
        "mode": manifest["mode"],
        "optics_candidate_file_sha256": sha256(raw_optics.encode()).hexdigest(),
        "fit_images": groups.fit_provenance,
        "validation_images": groups.check_provenance,
        "landmarks": [
            {"label": quality.marker_id, "xyz_board_mm": point.tolist(),
             "evidence": asdict(quality)}
            for point, quality in points
        ],
        "face_origin_known": False,
        "metric_impact_ready": False,
        "physically_validated": False,
    }
    camera_centres = [view.camera_from_board.inverse().translation_mm for view in fit]
    return result, camera_centres
