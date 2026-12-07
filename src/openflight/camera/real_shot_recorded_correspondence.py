"""Suggest labelled matches for an independent saved calibration view."""

from dataclasses import asdict
from hashlib import sha256

import numpy as np

from .continuous_recording import read_payload
from .experimental_face_markers import extract_offline_marker_components
from .real_shot_marker_correspondence import UnlabelledMarkerView, associate_registered_candidates
from .real_shot_multiview_calibration import (
    MarkerCalibrationQuality,
    MultiviewMarkerGeometry,
    RegisteredMarkerView,
    _club_recording_candidate,
    _fit_recording_multiview_candidate,
)
from .recording_observations import decode_recorded_luma
from .subpixel_marker import refine_observed_marker


def _int_exact(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _target_frame(manifest, raw_target):
    if not isinstance(raw_target, dict) or set(raw_target) != {
        "index", "frame_sha256", "board_pixels_px",
    } or not _int_exact(raw_target.get("index")):
        raise ValueError("Supply the target frame index, payload hash, and confirmed board order")
    index = raw_target["index"]
    entry = next((frame for frame in manifest["frames"] if frame["index"] == index), None)
    if entry is None or raw_target["frame_sha256"] != entry["sha256"]:
        raise ValueError("Target annotation must match the saved frame payload")
    return entry


def _candidate_pixels(image, threshold, *, accept_pixel=None):
    shapes = extract_offline_marker_components(
        image, threshold=threshold, min_area_px=4, max_area_px=80,
    )
    pixels = [
        shape.weighted_centroid_px for shape in shapes
        if max(shape.bounds_px[2:]) <= 15 and shape.local_contrast >= 25
        and (accept_pixel is None or accept_pixel(shape.weighted_centroid_px))
    ]
    if len(pixels) > 12:
        raise ValueError(
            "Too many competing reflections; use a clearer view or adjust the marker threshold"
        )
    return np.asarray(pixels, dtype=np.float64).reshape(-1, 2)



def _refine_candidate_pixels(image, candidates):
    """Refine each existing original-luma component independently, without making new detections."""
    pixels, basis = [], []
    for centroid in candidates:
        method = "original_luma_subpixel_candidate"
        try:
            refined = refine_observed_marker(image, centroid)
            if refined is None:
                refined = refine_observed_marker(image, centroid, allow_censored_core=True)
                method = "clipped_luma_wings_subpixel_candidate"
        except np.linalg.LinAlgError:
            refined = None
        if refined is None:
            pixels.append(centroid.tolist())
            basis.append("component_weighted_centroid")
        else:
            pixels.append(list(refined))
            basis.append(method)
    return np.asarray(pixels, dtype=np.float64).reshape(-1, 2), basis


def _review_candidate_pixels(image, threshold):
    return _refine_candidate_pixels(image, _candidate_pixels(image, threshold))


def suggest_unlabelled_anchor_pixels(stream, manifest, data):
    """Offer original visible reflection candidates without assigning labels."""
    receipt = data.get("frame")
    if not isinstance(receipt, dict) or set(receipt) != {"index", "frame_sha256"}:
        raise ValueError("Select the original anchor frame with its payload hash")
    index = receipt["index"]
    entry = next((frame for frame in manifest["frames"] if frame["index"] == index), None)
    if not _int_exact(index) or entry is None or entry["sha256"] != receipt["frame_sha256"]:
        raise ValueError("Anchor frame must match its original payload hash")
    threshold = data.get("marker_threshold", 100)
    if not _int_exact(threshold) or not 1 <= threshold <= 254:
        raise ValueError("Marker threshold must be between 1 and 254")
    mode = manifest["mode"]
    if not 80 <= mode["width"] <= 1920 or not 80 <= mode["height"] <= 1200:
        raise ValueError("Anchor candidate review requires frames between 80×80 and 1920×1200")
    image = decode_recorded_luma(read_payload(stream, entry), mode)
    pixels, basis = _review_candidate_pixels(image, threshold)
    return {
        "index": index,
        "frame_sha256": entry["sha256"],
        "image_size": [mode["width"], mode["height"]],
        "marker_threshold": threshold,
        "unlabelled_pixels_px": pixels.tolist(),
        "localization_basis": basis,
        "evidence_class": "visible_candidate_requires_review",
    }


def _confirmed_anchor(annotations, index, image_size):
    for existing in annotations["fit_views"]:
        if existing["index"] == index:
            return RegisteredMarkerView(
                str(index), image_size, np.asarray(existing["board_pixels_px"]),
                existing["marker_pixels_px"],
            )
    raise ValueError("Select a fully labelled anchor from the fit views, not the held-out views")


def _seed_geometry(candidate):
    geometry = candidate["geometry"]
    return MultiviewMarkerGeometry(**{
        **geometry, "marker_quality": tuple(
            MarkerCalibrationQuality(**quality) for quality in geometry["marker_quality"]
        ),
    })


def _matching_signature(result):
    return (
        tuple((match.marker_id, match.candidate_index) for match in result.matches),
        result.abstentions,
    )


def _refine_stable_suggestions(image, candidates, resolve):
    baseline = resolve(candidates)
    weighted = ["component_weighted_centroid"] * len(candidates)
    if not baseline.matches:
        return baseline, candidates, weighted
    refined, basis = _refine_candidate_pixels(image, candidates)
    if np.array_equal(refined, candidates):
        return baseline, candidates, weighted
    try:
        alternative = resolve(refined)
    except (ValueError, np.linalg.LinAlgError):
        return baseline, candidates, weighted
    # Subpixel edge shape can change localization, not which observed blob
    # carries an ID suggestion. Never rescue ambiguity or assign new IDs.
    if _matching_signature(baseline) != _matching_signature(alternative):
        return baseline, candidates, weighted
    return alternative, refined, basis


def suggest_recording_marker_correspondence(stream, manifest, data):
    """Rebuild checked seed geometry and detect target pixels from the saved luma.

    Resulting suggestions neither change the input annotations nor replace
    the operator's review of the target image, IDs and board orientation.
    """
    target = data.get("target")
    entry = _target_frame(manifest, target)
    threshold, anchor_index = data.get("marker_threshold", 100), data.get("anchor_index")
    if not _int_exact(threshold) or not 1 <= threshold <= 254:
        raise ValueError("Marker threshold must be between 1 and 254")
    if not _int_exact(anchor_index):
        raise ValueError("Select an integer anchor frame index")
    if anchor_index == entry["index"]:
        raise ValueError("Target must be distinct from the anchor and fitted reference views")
    seed, checked_luminance = _fit_recording_multiview_candidate(stream, manifest, data)
    if any(
        frame["sha256"] == entry["sha256"]
        for frame in seed["fit_images"] + seed["validation_images"]
    ):
        raise ValueError("Target must have a different payload from all fit and held-out views")
    board, calibration = _club_recording_candidate(data, manifest)
    image = decode_recorded_luma(read_payload(stream, entry), manifest["mode"])
    if sha256(image.tobytes()).digest() in checked_luminance:
        raise ValueError("Choose a target with different luminance from all fit and held-out views")
    pixels = _candidate_pixels(image, threshold)
    anchor = _confirmed_anchor(data["annotations"], anchor_index, calibration.image_size)
    geometry = _seed_geometry(seed)
    corners = np.asarray(target["board_pixels_px"])

    def resolve(candidates):
        return associate_registered_candidates(
            calibration, board, geometry, anchor,
            UnlabelledMarkerView(str(entry["index"]), calibration.image_size, corners, candidates),
            max_board_rms_px=1.0, max_assignment_error_px=2.0, min_assignment_margin_px=0.5,
        )

    result, pixels, basis = _refine_stable_suggestions(image, pixels, resolve)
    return {
        **asdict(result),
        "frame_sha256": entry["sha256"],
        "candidate_pixels_px": pixels.tolist(),
        "localization_basis": basis,
        "marker_threshold": threshold,
        "evidence_class": "suggested_correspondence_requires_review",
    }


def suggest_nearby_recorded_dot_centres(stream, manifest, data):
    """Review raw pixels near operator-selected dots, without a model or another view."""
    from .subpixel_marker import refine_calibration_dot  # pylint: disable=import-outside-toplevel

    receipt = data.get("frame")
    if not isinstance(receipt, dict) or set(receipt) != {"index", "frame_sha256"}:
        raise ValueError("Select the original frame and payload hash")
    index = receipt["index"]
    entry = next((frame for frame in manifest["frames"] if frame["index"] == index), None)
    if not _int_exact(index) or entry is None or entry["sha256"] != receipt["frame_sha256"]:
        raise ValueError("Dot centres require the original frame payload hash")
    mode = manifest["mode"]
    size = mode["width"], mode["height"]
    points = data.get("marker_pixels_px")
    if not isinstance(points, dict) or not 1 <= len(points) <= 5 or any(
        key not in ("A", "B", "C", "D", "E") or not isinstance(point, list) or len(point) != 2
        or any(type(value) not in (int, float) or not 0 <= value < axis
               for value, axis in zip(point, size, strict=True))
        for key, point in points.items()
    ):
        raise ValueError("Choose one to five visible dot marks inside the camera image")
    image = decode_recorded_luma(read_payload(stream, entry), mode)
    result = {}
    for key, point in points.items():
        refined = refine_observed_marker(image, point, allow_censored_core=True)
        if refined is None:
            refined = refine_calibration_dot(image, point)
        if refined is not None and all(
            np.linalg.norm(np.asarray(refined) - other) >= 3 for label, other in points.items() if label != key
        ):
            result[key] = refined
    return {
        "index": index, "frame_sha256": entry["sha256"], "suggested_centres_px": result,
        "evidence_class": "local_original_luma_requires_review",
    }
