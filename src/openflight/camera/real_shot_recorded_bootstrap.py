"""Read-only fit suggestions from exact verified recording payloads."""

from dataclasses import asdict
from hashlib import sha256

import numpy as np

from .continuous_recording import read_payload
from .real_shot_marker_bootstrap import bootstrap_registered_marker_prefill
from .real_shot_marker_correspondence import UnlabelledMarkerView
from .real_shot_multiview_calibration import RegisteredMarkerView, _recording_candidate
from .real_shot_recorded_correspondence import _int_exact, _review_candidate_pixels, _target_frame
from .recording_observations import decode_recorded_luma


def _verified_views(stream, manifest, annotations):
    seen_payloads, seen_rasters = set(), set()
    for raw in annotations:
        entry = _target_frame(manifest, raw)
        digest = entry["sha256"]
        if digest in seen_payloads:
            raise ValueError("Bootstrap fit frame payloads must be distinct")
        image = decode_recorded_luma(read_payload(stream, entry), manifest["mode"])
        raster_digest = sha256(image.tobytes()).digest()
        if raster_digest in seen_rasters:
            raise ValueError("Bootstrap fit frame luminance must be distinct")
        seen_payloads.add(digest)
        seen_rasters.add(raster_digest)
        yield entry, image


def _selected_annotations(data):
    anchor, targets = data.get("anchor"), data.get("target_fit_views")
    if not isinstance(anchor, dict) or set(anchor) != {
        "index", "frame_sha256", "board_pixels_px", "marker_pixels_px",
    }:
        raise ValueError("Select a labelled anchor frame with its confirmed board order")
    if not isinstance(targets, list) or not 2 <= len(targets) <= 8:
        raise ValueError("Select two to eight fit-only target views")
    markers = anchor["marker_pixels_px"]
    if not isinstance(markers, dict) or len(markers) not in (4, 5):
        raise ValueError("Supply four or five observed local marker IDs on the anchor")
    return {name: value for name, value in anchor.items() if name != "marker_pixels_px"}, targets


def suggest_recording_marker_bootstrap(stream, manifest, data):
    """Suggest fit associations. Never fit or save a final calibration."""
    if data.get("rigid_board_attachment_confirmed") is not True:
        raise ValueError("Confirm that the checkerboard was rigidly attached to the club")
    threshold = data.get("marker_threshold", 100)
    if not _int_exact(threshold) or not 1 <= threshold <= 254:
        raise ValueError("Marker threshold must be between 1 and 254")
    if "validation_views" in data or "annotations" in data:
        raise ValueError("Do not submit independent validation frames to the bootstrap")
    raw_anchor, targets = _selected_annotations(data)
    board, calibration = _recording_candidate(data.get("optics_candidate_json"), manifest)
    width, height = calibration.image_size
    if not 80 <= width <= 1920 or not 80 <= height <= 1200:
        raise ValueError("Bootstrap requires frames between 80×80 and 1920×1200")
    payloads = _verified_views(stream, manifest, (raw_anchor, *targets))
    anchor_entry, _ = next(payloads)
    anchor = RegisteredMarkerView(
        str(anchor_entry["index"]), calibration.image_size,
        np.asarray(raw_anchor["board_pixels_px"]), data["anchor"]["marker_pixels_px"],
    )
    views, provenance = [], []
    for target, (entry, image) in zip(targets, payloads):
        pixels, basis = _review_candidate_pixels(image, threshold)
        views.append(UnlabelledMarkerView(
            str(entry["index"]), calibration.image_size, np.asarray(target["board_pixels_px"]),
            pixels,
        ))
        provenance.append({
            "index": entry["index"], "frame_sha256": entry["sha256"],
            "candidate_pixels_px": pixels.tolist(),
            "localization_basis": basis,
        })
    result = bootstrap_registered_marker_prefill(
        calibration, board, anchor, views, max_board_rms_px=1.0, max_reprojection_error_px=2.0,
        min_assignment_margin_px=0.5, min_ray_angle_deg=5.0,
    )
    return {
        **asdict(result),
        "anchor_index": anchor_entry["index"],
        "anchor_frame_sha256": anchor_entry["sha256"],
        "target_frames": provenance,
        "marker_threshold": threshold,
        "evidence_class": "bootstrap_fit_suggestion_requires_review",
    }
