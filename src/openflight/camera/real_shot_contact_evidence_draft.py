"""Assemble a non-saving clubface review from original-frame manual observations."""

import json
from hashlib import sha256
from math import hypot

import cv2 as cv
import numpy as np

from .contact_pixel_sensitivity import (
    review_contact_pixel_sensitivity,
    review_paired_contact_pixel_sensitivity,
)
from .continuous_recording import read_payload
from .real_shot_calibration import _geometry, _geometry_points
from .real_shot_metric_review import review_metric_impact
from .real_shot_multiview_calibration import _recording_candidate
from .recording_observations import decode_recorded_luma

# pylint: disable=no-member

_SOURCE = "operator_manual_visual_annotation"
_FIELDS = {
    "id",
    "optics_candidate_json",
    "calibration_id",
    "face_reference",
    "marker_ids_in_face_order",
    "marker_binding_source",
    "departure_confirmed",
    "annotations",
    "ball_radius_mm",
    "ball_radius_source",
    "phase_hypotheses",
    "phase_model_evidence",
    "tangency_tolerance_mm",
    "max_spread_mm",
    "check_pixel_sensitivity",
    "check_coupled_sensitivity",
    "check_marker_holdout",
}


def _text(data, name):
    value = data.get(name)
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 512:
        raise ValueError(f"Supply a nonempty value for {name}")
    return value.strip()


def _positive(data, name):
    value = data.get(name)
    if type(value) not in (int, float) or not 0 < value < float("inf"):
        raise ValueError(f"{name} must be finite and positive")
    return value


def _candidate(raw, manifest):
    _recording_candidate(raw, manifest)
    candidate = json.loads(raw)
    _text(candidate, "recording_id")
    return candidate


def _face_reference(data):
    face = data.get("face_reference")
    if not isinstance(face, dict) or face.get("surface") not in ("planar", "curved"):
        raise ValueError("Supply independently measured, face-local planar or curved geometry")
    curved = face["surface"] == "curved"
    family = face.get("family", None if curved else "iron")
    if family not in (("driver", "wood", "hybrid") if curved else ("iron", "wedge", "hybrid")):
        raise ValueError("Choose a club family matching the measured planar or curved face")
    common = {"surface", "family", "model_id", "evidence_source", "face_outline_xy_mm"}
    measured_xyz = curved or "marker_xyz_mm" in face
    markers_key = "marker_xyz_mm" if measured_xyz else "marker_xy_mm"
    radii_keys = ("bulge_radius_mm", "roll_radius_mm") if curved else ()
    if set(face) - (common | {markers_key, *radii_keys}):
        raise ValueError("Supply independently measured, face-local planar or curved geometry")
    radii = {key: _positive(face, key) for key in radii_keys}
    geometry_key = "marker_xyz_mm" if curved else "marker_xy_mm"
    points = face.get(markers_key)
    if measured_xyz and not curved:
        _geometry_points(face, markers_key, 4, 5, 3)
        # Plane shape and marker height are independent. Screen the projected
        # footprint as before, but preserve qualified measured XYZ for pose.
        points = [row[:2] for row in points]
    geometry = _geometry(
        {
            "surface": face["surface"],
            geometry_key: points,
            "face_outline_xy_mm": face.get("face_outline_xy_mm"),
            **(
                {
                    "model_id": _text(face, "model_id"),
                    "evidence_source": _text(face, "evidence_source"),
                    **radii,
                }
                if curved
                else {}
            ),
        }
    )
    markers = face[markers_key] if measured_xyz else [
        [*point, 0.0] for point in geometry[geometry_key]
    ]
    outline = geometry["face_outline_xy_mm"]
    if cv.pointPolygonTest(np.asarray(outline, np.float32), (0.0, 0.0), False) <= 0:
        raise ValueError(
            "The independently identified face centre must be inside the measured perimeter"
        )
    ids = data.get("marker_ids_in_face_order")
    if (
        not isinstance(ids, list)
        or len(ids) != len(markers)
        or any(
            not isinstance(name, str) or name != name.strip() or not 1 <= len(name) <= 32
            for name in ids
        )
        or len(set(ids)) != len(ids)
    ):
        raise ValueError(
            "Provide one distinct, measured identity for each dot in the face reference"
        )
    width, height = np.ptp(outline, axis=0)
    model = {
        "family": family,
        "model_id": _text(face, "model_id"),
        "surface": face["surface"],
        "width_mm": float(width),
        "height_mm": float(height),
        "evidence_source": _text(face, "evidence_source"),
        **radii,
    }
    return (
        model,
        outline,
        dict(zip(ids, markers, strict=True)),
    )


def _pixels(points, mode, lower, upper):
    if (
        not isinstance(points, list)
        or not lower <= len(points) <= upper
        or any(
            not isinstance(point, list)
            or len(point) != 2
            or any(type(value) not in (int, float) for value in point)
            or not (0 <= point[0] < mode["width"] and 0 <= point[1] < mode["height"])
            for point in points
        )
        or len({tuple(point) for point in points}) != len(points)
    ):
        raise ValueError(
            f"Supply {lower}–{upper} distinct observed pixel positions inside the original raster"
        )
    return points


def _endpoint(item, mode, identities):
    if (
        not isinstance(item, dict)
        or set(item)
        != {
            "index",
            "frame_sha256",
            "marker_xy_px_by_id",
            "rim_xy_px",
            "source",
        }
        or item["source"] != _SOURCE
    ):
        raise ValueError(
            "Use manual observations on the original raster, not candidate or estimated points"
        )
    markers = item["marker_xy_px_by_id"]
    if not isinstance(markers, dict) or markers.keys() - identities.keys():
        raise ValueError("Each observed dot must be assigned a measured identity")
    _pixels(list(markers.values()), mode, 4, 5)
    rim = _pixels(item["rim_xy_px"], mode, 8, 128)
    return {
        "index": item["index"],
        "markers": [
            {"id": name, "status": "observed", "xy_px": markers[name]}
            for name in identities
            if name in markers
        ],
        "ball_pixel_evidence": "observed_silhouette_rim",
        "silhouette_rim_px": rim,
    }


def _original_pair(stream, manifest, annotations):
    indexes = [item["index"] for item in annotations]
    if (
        not all(isinstance(index, int) and not isinstance(index, bool) for index in indexes)
        or indexes[1] != indexes[0] + 1
    ):
        raise ValueError("Select adjacent original frames in last-stationary, first-departed order")
    by_index = {entry["index"]: entry for entry in manifest["frames"]}
    entries = [by_index.get(index) for index in indexes]
    hashes = [entry["sha256"] if entry is not None else None for entry in entries]
    if (
        None in hashes
        or len(set(hashes)) != 2
        or hashes != [item["frame_sha256"] for item in annotations]
    ):
        raise ValueError("The annotated frame hashes do not match two distinct original frames")
    mode = manifest["mode"]
    images = [decode_recorded_luma(read_payload(stream, entry), mode) for entry in entries]
    if any(image.shape != (mode["height"], mode["width"]) for image in images):
        raise ValueError("Decoded frame dimensions do not match the recording mode")
    if np.array_equal(*images):
        raise ValueError("The two original frames have identical luminance")
    return indexes, hashes


def _review_marker_holdout(endpoints, baseline, evaluate):
    """Fit alternatives without changing the saved annotations or the chosen result."""
    rows = []
    for side, endpoint in enumerate(endpoints):
        markers = endpoint["markers"]
        shifts = []
        attempted = len(markers) if len(markers) == 5 else 0
        for omitted in range(attempted):
            candidate = endpoints.copy()
            candidate[side] = {
                **endpoint, "markers": markers[:omitted] + markers[omitted + 1:],
            }
            try:
                impact = evaluate(candidate)
            except (ValueError, cv.error, np.linalg.LinAlgError):
                continue
            if impact is not None:
                shifts.append(hypot(impact["x_mm"] - baseline["x_mm"],
                                    impact["y_mm"] - baseline["y_mm"]))
        rows.append({
            "frame_index": endpoint["index"], "attempted": attempted, "supported": len(shifts),
            "max_shift_mm": max(shifts, default=None),
        })
    return {
        "method": "one_observed_marker_held_out_per_trial",
        "frames": rows, "physically_validated": False,
    }


def review_recorded_contact_draft(stream, manifest, data):
    """Review an operator-confirmed bracket; never save results or certify physical precision."""
    if set(data) - _FIELDS or data.get("id") != manifest["id"]:
        raise ValueError("A guided draft accepts only non-saving evidence for this recording")
    if data.get("departure_confirmed") is not True:
        raise ValueError("Confirm the last stationary and first departed ball frames")
    stress = data.get("check_pixel_sensitivity", False)
    if not isinstance(stress, bool):
        raise ValueError("Pixel sensitivity must be explicitly enabled or disabled")
    coupled = data.get("check_coupled_sensitivity", False)
    if not isinstance(coupled, bool):
        raise ValueError("Coupled sensitivity must be explicitly enabled or disabled")
    holdout = data.get("check_marker_holdout", False)
    if not isinstance(holdout, bool):
        raise ValueError("Marker holdout must be explicitly enabled or disabled")
    annotations = data.get("annotations")
    if not isinstance(annotations, list) or len(annotations) != 2:
        raise ValueError("Supply manual observations for both endpoints")
    model, outline, marker_xyz = _face_reference(data)
    endpoints = [_endpoint(item, manifest["mode"], marker_xyz) for item in annotations]
    indexes, hashes = _original_pair(stream, manifest, annotations)
    ball_source = _text(data, "ball_radius_source")
    raw_optics = data.get("optics_candidate_json")
    candidate = _candidate(raw_optics, manifest)
    document = {
        "schema": "openflight-contact-evidence-v1",
        "recording_id": manifest["id"],
        "calibration_id": _text(data, "calibration_id"),
        "pose_evidence": _SOURCE,
        "ball_evidence": f"{_SOURCE}; radius: {ball_source}",
        "departure_bracket_indexes": indexes,
        "frame_sha256": hashes,
        "face": model,
        "outline_xy_mm": outline,
        "ball_radius_mm": _positive(data, "ball_radius_mm"),
        "tangency_tolerance_mm": _positive(data, "tangency_tolerance_mm"),
        "max_spread_mm": _positive(data, "max_spread_mm"),
        "bound_image_evidence": {
            "optics_candidate": candidate,
            "measured_marker_xyz_mm": marker_xyz,
            "marker_binding_source": _text(data, "marker_binding_source"),
            "endpoints": endpoints,
            "phase_hypotheses": data.get("phase_hypotheses"),
            "phase_model_evidence": _text(data, "phase_model_evidence"),
        },
    }
    try:
        result = review_metric_impact(manifest, document)
    except cv.error as error:
        raise ValueError(
            "The supplied observations cannot support the calibrated pose or optical sphere"
        ) from error
    if (stress or coupled or holdout) and result["impact"] is not None:
        bound = document["bound_image_evidence"]

        def _scenario(shifted):
            candidate_document = {
                **document, "bound_image_evidence": {**bound, "endpoints": shifted},
            }
            return review_metric_impact(manifest, candidate_document)["impact"]

        mode = manifest["mode"]
        image_size = (mode["width"], mode["height"])
        if stress:
            result["pixel_sensitivity"] = review_contact_pixel_sensitivity(
                endpoints, image_size, result["impact"], _scenario,
            )
        if coupled:
            result["coupled_pixel_sensitivity"] = review_paired_contact_pixel_sensitivity(
                endpoints, image_size, result["impact"], _scenario,
            )
        if holdout:
            result["marker_holdout"] = _review_marker_holdout(
                endpoints, result["impact"], _scenario,
            )
    return {
        **result,
        "archived": False,
        "evidence_source": _SOURCE,
        "frame_sha256": hashes,
        "optics_candidate_file_sha256": sha256(raw_optics.encode()).hexdigest(),
    }
