"""Review two saved luma frames without producing calibrated evidence."""

from base64 import b64encode

import cv2 as cv
import numpy as np

from .continuous_recording import read_payload
from .optical_rim_candidate import propose_optical_rim_candidate
from .partial_optical_rim_candidate import propose_partial_optical_rim_candidate
from .recording_observations import decode_recorded_luma

# pylint: disable=no-member


def _bound_entries(manifest, data):
    if data.get("mode") != manifest["mode"]:
        raise ValueError("Rim review mode does not match the saved recording")
    indexes = data.get("indexes")
    if (not isinstance(indexes, list) or len(indexes) != 2
            or any(not isinstance(i, int) or isinstance(i, bool) for i in indexes)
            or not 0 <= indexes[0] < indexes[1] < len(manifest["frames"])
            or indexes[1] != indexes[0] + 1):
        raise ValueError("Select two adjacent endpoint frames from the saved recording")
    entries = [manifest["frames"][i] for i in indexes]
    hashes = [entry["sha256"] for entry in entries]
    if hashes != data.get("frame_sha256") or len(set(hashes)) != 2:
        raise ValueError("Rim review needs the hashes of two distinct saved frames")
    return entries


def _roi(data, dimensions):
    boxes = data.get("independent_roi_xyxy")
    if not isinstance(boxes, list) or len(boxes) != 2:
        raise ValueError("Supply an independent ROI for each endpoint")
    width, height = dimensions
    for coordinates in boxes:
        if (not isinstance(coordinates, list) or len(coordinates) != 4
                or any(not isinstance(i, int) or isinstance(i, bool) for i in coordinates)):
            raise ValueError("Each ROI must be four original-image pixel coordinates")
        x0, y0, x1, y1 = coordinates
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height and min(x1-x0, y1-y0) >= 9):
            raise ValueError("Each ROI must be a box inside the saved raster")
    return boxes


def _partial_settings(data, boxes):
    if "partial_endpoints" not in data:
        return [None, None]
    partial = data["partial_endpoints"]
    if not isinstance(partial, list) or len(partial) != 2:
        raise ValueError("Select known occlusion separately for each saved frame")
    for option, box in zip(partial, boxes):
        if option is None:
            continue
        if not isinstance(option, dict) or set(option) != {
            "center_radius_px", "occlusion_xyxy", "confirmed_visible_occluder",
        } or option["confirmed_visible_occluder"] is not True:
            raise ValueError("Confirm a known visible occluder, not only a missing signal")
        proposal, obstruction = option["center_radius_px"], option["occlusion_xyxy"]
        if (not isinstance(proposal, list) or len(proposal) != 3
                or any(not isinstance(value, (int, float)) or isinstance(value, bool)
                       or not np.isfinite(value) for value in proposal)):
            raise ValueError("Use finite independent center and radius")
        if (not isinstance(obstruction, list) or len(obstruction) != 4
                or any(not isinstance(value, int) or isinstance(value, bool)
                       for value in obstruction)):
            raise ValueError("Use integer occlusion box coordinates")
        left, top, right, bottom = box
        x0, y0, x1, y1 = obstruction
        x, y, radius = proposal
        if not (left <= x < right and top <= y < bottom and radius > 0
                and left <= x0 < x1 <= right and top <= y0 < y1 <= bottom):
            raise ValueError("Keep the center and occlusion inside the original review box")
    return partial


def _partial_frame(image, roi, settings, partial):
    x0, y0, x1, y1 = roi
    crop = image[y0:y1, x0:x1]
    left, top, right, bottom = partial["occlusion_xyxy"]
    mask = np.zeros(crop.shape, np.bool_)
    mask[top-y0:bottom-y0, left-x0:right-x0] = True
    cx, cy, radius = partial["center_radius_px"]
    if not settings["radius_range_px"][0] <= radius <= settings["radius_range_px"][1]:
        raise ValueError("Partial review radius disagrees with the independent radius interval")
    rim = propose_partial_optical_rim_candidate(
        crop, center_xy_px=(cx-x0, cy-y0), radius_px=radius,
        known_occlusion_mask=mask, thresholds=settings["thresholds"],
        clip_level=settings["clip_level"],
    )
    row = {
        "status": rim.status,
        "samples_xy_px": [(x + x0, y + y0) for x, y in rim.samples_xy_px],
        "supported_angular_span_deg": rim.angular_span_deg,
    }
    if rim.subpixel is not None:
        row["partial_subpixel_comparison"] = _subpixel_row(rim.subpixel, x0, y0)
    return row


def _subpixel_row(refined, x0, y0):
    def original(point):
        return point[0] + x0, point[1] + y0

    return {
        "status": "interpolated_visible_edges_only",
        "fitted_center_xy_px": original(refined.fitted_center_xy_px),
        "fitted_radius_px": refined.fitted_radius_px,
        "supported_angular_span_deg": refined.angular_span_deg,
        "edges": [
            {
                "inside_xy_px": original(edge.inside_xy_px),
                "outside_xy_px": original(edge.outside_xy_px),
                "interpolated_xy_px": original(edge.interpolated_xy_px),
            }
            for edge in refined.edges
        ],
    }



def _review_frame(image, entry, roi, settings, partial):
    row = {"index": entry["index"], "sha256": entry["sha256"], "roi_xyxy": roi}
    if partial is not None:
        row["occlusion_xyxy"] = partial["occlusion_xyxy"]
    try:
        if partial is None:
            rim = propose_optical_rim_candidate(image, roi=roi, **settings)
            row.update(status=rim.status, samples_xy_px=rim.samples_xy_px.tolist(),
                       threshold_shift_px=rim.max_threshold_shift_px)
        else:
            row.update(_partial_frame(image, roi, settings, partial))
        row["reason"] = None
    except (ValueError, cv.error) as error:
        row.update(status="withheld", reason=str(error) if isinstance(error, ValueError) else
                   "Contour fitting could not support this frame", samples_xy_px=[])
    ok, png = cv.imencode(".png", image)
    if not ok:
        raise ValueError("Unable to display saved rim-review frame")
    return {**row, "original_png_base64": b64encode(png).decode("ascii")}


def review_recorded_rim_pair(stream, manifest, data):
    """Return candidate-only evidence for two hash-checked original rasters."""
    mode = manifest["mode"]
    entries = _bound_entries(manifest, data)
    boxes = _roi(data, (mode["width"], mode["height"]))
    partials = _partial_settings(data, boxes)
    settings = {key: data.get(key) for key in ("thresholds", "radius_range_px", "clip_level")}
    if (not isinstance(settings["thresholds"], list)
            or not isinstance(settings["radius_range_px"], list)
            or len(settings["radius_range_px"]) != 2
            or any(not isinstance(value, (float, int)) or isinstance(value, bool)
                   for value in settings["radius_range_px"])
            or settings["clip_level"] is None):
        raise ValueError("Supply luma levels, independent radius bounds and a clipping code")
    payloads = [read_payload(stream, entry) for entry in entries]
    rasters = [decode_recorded_luma(payload, mode) for payload in payloads]
    if any(image.shape != (mode["height"], mode["width"]) for image in rasters):
        raise ValueError("Decoded frame dimensions do not match the saved mode")
    if np.array_equal(*rasters):
        raise ValueError("The two saved frames have identical original luminance")
    results = [_review_frame(image, entry, roi, settings, partial)
               for image, entry, roi, partial in zip(rasters, entries, boxes, partials)]
    return {
        "recording_id": manifest["id"], "mode": mode, "endpoints": results,
        "status": "pair_candidates_only" if all(row["samples_xy_px"] for row in results)
        else "pair_withheld",
        "physically_validated": False, "sensor_contact_time_known": False,
    }
