"""Review two saved luma frames without producing calibrated evidence."""

from base64 import b64encode

import cv2 as cv
import numpy as np

from .continuous_recording import read_payload
from .optical_rim_candidate import propose_optical_rim_candidate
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


def _review_frame(image, entry, roi, settings):
    row = {"index": entry["index"], "sha256": entry["sha256"], "roi_xyxy": roi}
    try:
        rim = propose_optical_rim_candidate(image, roi=roi, **settings)
    except (ValueError, cv.error) as error:
        row.update(status="withheld", reason=str(error) if isinstance(error, ValueError) else
                   "Contour fitting could not support this frame", samples_xy_px=[])
    else:
        row.update(status=rim.status, reason=None, samples_xy_px=rim.samples_xy_px.tolist(),
                   threshold_shift_px=rim.max_threshold_shift_px)
    ok, png = cv.imencode(".png", image)
    if not ok:
        raise ValueError("Unable to display saved rim-review frame")
    return {**row, "original_png_base64": b64encode(png).decode("ascii")}


def review_recorded_rim_pair(stream, manifest, data):
    """Return candidate-only evidence for two hash-checked original rasters."""
    mode = manifest["mode"]
    entries = _bound_entries(manifest, data)
    boxes = _roi(data, (mode["width"], mode["height"]))
    settings = {key: data.get(key) for key in ("thresholds", "radius_range_px", "clip_level")}
    if (not isinstance(settings["thresholds"], list)
            or not isinstance(settings["radius_range_px"], list)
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
    results = [_review_frame(image, entry, roi, settings)
               for image, entry, roi in zip(rasters, entries, boxes)]
    return {
        "recording_id": manifest["id"], "mode": mode, "endpoints": results,
        "status": "pair_candidates_only" if all(row["samples_xy_px"] for row in results)
        else "pair_withheld",
        "physically_validated": False, "sensor_contact_time_known": False,
    }
