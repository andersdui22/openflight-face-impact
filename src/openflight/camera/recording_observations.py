"""Uncalibrated observations from immutable offline diagnostic recordings."""

import csv
import io
import json
from dataclasses import asdict
from hashlib import sha256
from statistics import median
from zipfile import ZIP_DEFLATED, ZipFile

import cv2 as cv
import numpy as np

from .continuous_recording import read_payload, shot_metadata
from .experimental_face_markers import (
    extract_offline_marker_components,
    extract_unlabelled_bright_markers,
)
from .offline_marker_tracking import MarkerTracker
from .windows_media_foundation import analysis_raster, validated_mode

VERSION = "offline-observations-5"
MAX_OCCLUSION_FRAMES = 5
MAX_COMPACT_ORIGINAL_BYTES = 36 * 1024**2


def decode_recorded_luma(payload, mode):
    if mode["pixel_format"] == "GRAY8":
        return np.frombuffer(payload, dtype=np.uint8).reshape(mode["height"], mode["width"])
    return analysis_raster(payload, validated_mode(mode))


def ball_observation(image, threshold, minimum_area):
    """Return one isolated round component, or leave the observation uncertain."""
    for level in dict.fromkeys((threshold, round(threshold * 0.8))):
        candidates = _ball_candidates(image, level, minimum_area)
        if candidates:
            return candidates[0] if len(candidates) == 1 else None
    return None


def _ball_candidates(image, threshold, minimum_area):
    mask = (image >= max(1, threshold)).astype(np.uint8)
    contours, _ = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    height, width = image.shape
    candidates = []
    for contour in contours:
        area = cv.contourArea(contour)
        x0, y0, w, h = cv.boundingRect(contour)
        if area < minimum_area or min(w, h) < 7 or max(w, h) > 1.6 * min(w, h):
            continue
        if x0 <= 0 or y0 <= 0 or x0 + w >= width or y0 + h >= height:
            continue
        (x, y), radius = cv.minEnclosingCircle(contour.astype(np.float32))
        if radius <= 0 or radius > min(image.shape) / 4:
            continue
        fill = area / (np.pi * radius**2)
        hull = cv.convexHull(contour)
        perimeter = cv.arcLength(hull, True)
        circularity = 4 * np.pi * cv.contourArea(hull) / perimeter**2 if perimeter else 0
        if fill >= 0.40 and circularity >= 0.65:
            candidates.append({"x": x, "y": y, "radius": radius, "shape_score": min(1.0, float(fill))})
    return candidates


class BallContinuity:
    """Track a stationary candidate and observed relocation without inferring contact."""

    def __init__(self):
        self.anchor = None
        self.streak = 0
        self.candidate = None
        self.missing = 0
        self.departed = False

    def observe(self, ball, repeated):
        if self.departed:
            return "ball_departed"
        if repeated or ball is None:
            self.candidate = None
            self.missing += 1
            if self.missing > MAX_OCCLUSION_FRAMES or self.streak < 3:
                self.streak = 0
                self.anchor = None
            if repeated:
                return "ball_detection_uncertain"
            return "ball_temporarily_occluded" if self.anchor is not None else "ball_not_detected"
        self.missing = 0
        if self.anchor is None:
            self.anchor = ball
        vector = np.array([ball["x"] - self.anchor["x"], ball["y"] - self.anchor["y"]])
        distance = float(np.linalg.norm(vector))
        ratio = ball["radius"] / self.anchor["radius"]
        if not 0.65 <= ratio <= 1.5:
            self.candidate = None
            if self.streak < 3:
                self.streak = 1
                self.anchor = ball
            return "ball_detection_uncertain"
        if distance <= max(2, self.anchor["radius"] * 0.35):
            self.candidate = None
            self.streak += 1
            return "ball_stable" if self.streak >= 3 else "ball_candidate"
        if self.streak < 3:
            self.anchor = ball
            self.streak = 1
            return "ball_candidate"
        if distance < self.anchor["radius"]:
            self.candidate = None
            return "ball_detection_uncertain"
        if self.candidate is not None:
            previous_distance = float(np.linalg.norm(self.candidate))
            outward = distance - previous_distance >= max(2, self.anchor["radius"] * 0.2)
            aligned = float(np.dot(vector, self.candidate)) >= 0.7 * distance * previous_distance
            if outward and aligned:
                self.departed = True
                return "ball_departed"
        self.candidate = vector
        return "ball_departure_candidate"


def effective_marker_max_area_px(marker_max_area, minimum_area):
    """Return the marker area cap extraction applies."""
    return min(marker_max_area, max(32, minimum_area - 1))


def analyze_recording(stream, manifest, threshold, minimum_area, marker_count, *, marker_tracker=None, marker_min_area=5,
                      marker_max_area=400, weak_threshold=45, marker_threshold=None,
                      include_real_shot_tracking=False, face_corners_mm=None, club_profile=None):
    """Analyze the persisted frame index one payload at a time."""
    tracker = BallContinuity()
    marker_tracker = marker_tracker or MarkerTracker()
    marker_threshold = threshold if marker_threshold is None else marker_threshold
    real_shots = None
    luma_origins = {}
    identical_luma_new_payloads = 0
    if include_real_shot_tracking:
        from .real_shot_tracking import RealShotTracker

        real_shots = RealShotTracker(
            face_corners_mm=face_corners_mm, ball_threshold=threshold,
            ball_minimum_area=minimum_area, marker_threshold=marker_threshold, club_profile=club_profile,
        )
    marker_area_cap = effective_marker_max_area_px(marker_max_area, minimum_area)
    first_by_hash = {}
    observations = []
    previous_hash = None
    previous_sequence = None
    for entry in manifest["frames"]:
        payload = read_payload(stream, entry)
        digest = entry["sha256"]
        first_index = first_by_hash.setdefault(digest, entry["index"])
        duplicate_of = first_index if first_index != entry["index"] else None
        adjacent = digest == previous_hash
        previous_hash = digest
        sample = entry["driver_sample"] or {}
        sequence = sample.get("delivery_sequence")
        sequence_delta = (
            sequence - previous_sequence if type(sequence) is int and type(previous_sequence) is int else None
        )
        previous_sequence = sequence
        if sequence_delta is not None and sequence_delta != 1:
            tracker = BallContinuity()
        repeated = duplicate_of is not None or (sequence_delta is not None and sequence_delta <= 0)
        image = decode_recorded_luma(payload, manifest["mode"])
        if real_shots is not None:
            # Ball and marker evidence lives in decoded luminance, not chroma bytes.
            # Keep the older packet diagnostics/tracker path separate and unchanged.
            luma_hash = sha256(np.ascontiguousarray(image)).digest()
            index = entry["index"]
            luma_origin = luma_origins.setdefault(luma_hash, index)
            luma_repeat = luma_origin != index
            identical_luma_new_payloads += luma_repeat and duplicate_of is None
            real_shots.observe_image(
                image, index, duplicate=luma_repeat, delivery_sequence=sequence,
                delivery_discontinuity=sample.get("discontinuity"),
            )
        ball = ball_observation(image, threshold, minimum_area)
        if ball:
            marker_image = image.copy()
            cv.circle(marker_image, (round(ball["x"]), round(ball["y"])), round(ball["radius"]) + 2, 0, -1)
        else:
            marker_image = image
        shapes = []
        try:
            components = extract_offline_marker_components(
                marker_image, threshold=marker_threshold,
                min_area_px=marker_min_area, max_area_px=marker_area_cap,
            )
            markers = [list(shape.weighted_centroid_px) for shape in components]
            if len(markers) <= marker_count:
                shapes = [asdict(shape) for shape in components]
        except ValueError:
            markers = None
        tracking_points = ([shape["weighted_centroid_px"] for shape in shapes]
                           if markers is not None and len(markers) <= marker_count else None)
        marker_tracking = marker_tracker.update(tracking_points, duplicate=duplicate_of is not None,
                                                sequence_delta=sequence_delta)
        if (tracking_points is not None and len(tracking_points) == 3 and weak_threshold < marker_threshold and
                marker_tracking["status"] in {"observed", "reacquired"}):
            _recover_weak_observation(marker_image, marker_tracking, weak_threshold,
                                      marker_min_area, marker_max_area)
        observations.append({
            "index": entry["index"], "ball": ball, "state": tracker.observe(ball, repeated),
            "marker_candidates": markers if markers is not None and len(markers) <= marker_count else None,
            "marker_shapes": shapes, "marker_tracking": marker_tracking,
            "marker_candidate_count": len(markers) if markers is not None else None,
            "adjacent_duplicate": adjacent,
            "duplicate_of_index": duplicate_of,
            "payload_sha256": digest,
            "delivery_sequence_delta": sequence_delta,
            "host_timestamp_ns": entry["host_timestamp_ns"],
            "driver_sample_time_100ns": sample.get("sample_time_100ns"),
            "native_callback_qpc_ticks": sample.get("native_callback_qpc_ticks"),
            "qpc_frequency_hz": sample.get("qpc_frequency_hz"),
            "delivery_sequence": sequence,
        })
    departure = next((item["index"] for item in observations if item["state"] == "ball_departure_candidate"), None)
    confirmation_position = next((position for position, item in enumerate(observations)
                                  if item["state"] == "ball_departed"), None)
    confirmed = observations[confirmation_position]["index"] if confirmation_position is not None else None
    if confirmation_position:
        departure = observations[confirmation_position - 1]["index"]
    count = len(observations)
    duration_ns = observations[-1]["host_timestamp_ns"] - observations[0]["host_timestamp_ns"] if count > 1 else 0
    return {
        "observed_host_fps": (count - 1) * 1e9 / duration_ns if duration_ns > 0 else None,
        "ball_candidate_rate": sum(item["ball"] is not None for item in observations) / count if count else None,
        "marker_candidate_histogram": {
            str(number): sum(item["marker_candidate_count"] == number for item in observations)
            for number in range(max(5, marker_count + 1))
        },
        "analysis_version": VERSION, "validation_status": "uncalibrated_diagnostic",
        "recording_id": manifest["id"], "recording_state": manifest["state"],
        "capture_sha": manifest["app_sha"], "mode": manifest["mode"],
        "driver_controls": manifest.get("driver_controls"),
        "marker_tracking": {**marker_tracker.metadata(), "threshold": marker_threshold,
                            "weak_threshold": weak_threshold,
                            "min_area_px": marker_min_area, "max_area_px": marker_area_cap},
        "threshold": threshold, "minimum_area": minimum_area, "expected_markers": marker_count,
        "received": manifest["result"].get("received"), "written": manifest["result"].get("written"),
        "indexed": len(observations), "unique_payloads": len(first_by_hash),
        "repeated_payloads": len(observations) - len(first_by_hash),
        "driver_intervals_ms": _intervals(observations, "driver_sample_time_100ns", 10_000),
        "host_intervals_ms": _intervals(observations, "host_timestamp_ns", 1_000_000),
        "delivery_sequence_gap_count": sum(
            delta is not None and delta > 1 for delta in (item["delivery_sequence_delta"] for item in observations)
        ),
        "departure_candidate_index": departure, "departure_observed_index": confirmed,
        **({} if real_shots is None else {"real_shot_tracking": {
            **real_shots.report(),
            "luma_frame_counts": {
                "reviewed": count, "unique": len(luma_origins),
                "repeated": count - len(luma_origins),
                "distinct_payloads_with_repeated_luma": identical_luma_new_payloads,
            },
        }}),
        "marker_exact_count_rate": sum(item["marker_candidate_count"] == marker_count
                                       for item in observations) / count if count else None,
        "frames": observations,
    }



def _recover_weak_observation(image, tracking, threshold, min_area, max_area):
    """Report one separately visible faint component near an unobserved prediction."""
    missing = next((track for track in tracking["tracks"] if not track["observed"]), None)
    if missing is None or missing["position_px"] is None:
        return
    x, y = missing["position_px"]
    left, top = max(0, round(x) - 8), max(0, round(y) - 8)
    crop = image[top:round(y) + 9, left:round(x) + 9]
    try:
        blobs = extract_unlabelled_bright_markers(
            crop, threshold=threshold, expected_count=None, include_shapes=True,
            min_area_px=min_area, max_area_px=max_area,
        ).shapes
    except ValueError:
        return
    if len(blobs) != 1 or blobs[0].local_contrast < 12:
        return
    point = np.array(blobs[0].weighted_centroid_px) + [left, top]
    if np.linalg.norm(point - [x, y]) > 2 or any(
        np.linalg.norm(point - track["position_px"]) < 8
        for track in tracking["tracks"] if track["observed"]
    ):
        return
    # Keep weak observations separate from accepted geometry and continuity.
    missing["weak_candidate_px"] = point.tolist()


def _intervals(frames, field, units_per_ms):
    values = [
        (right[field] - left[field]) / units_per_ms
        for left, right in zip(frames, frames[1:])
        if left[field] is not None and right[field] is not None
    ]
    if not values:
        return None
    return {"count": len(values), "min": min(values), "median": median(values), "max": max(values),
            "zero_count": values.count(0), "negative_count": sum(value < 0 for value in values)}


def compact_report(stream, manifest, report, *, original_center_frame=None):
    """Build a bounded contact sheet and optionally include exact local payloads."""
    table = io.StringIO()
    writer = csv.writer(table)
    writer.writerow(("index", "state", "adjacent_duplicate", "duplicate_of_index", "payload_sha256",
                     "delivery_sequence", "delivery_sequence_delta", "host_ns", "driver_100ns",
                     "callback_ticks", "ball_x", "ball_y", "ball_radius", "marker_candidate_count", "marker_tracking"))
    for item in report["frames"]:
        ball = item["ball"] or {}
        writer.writerow((item["index"], item["state"], item["adjacent_duplicate"],
                         item["duplicate_of_index"], item["payload_sha256"],
                         item["delivery_sequence"], item["delivery_sequence_delta"],
                         item["host_timestamp_ns"], item["driver_sample_time_100ns"],
                         item["native_callback_qpc_ticks"], ball.get("x"), ball.get("y"),
                         ball.get("radius"), item["marker_candidate_count"], json.dumps(item["marker_tracking"])))
    anchor = original_center_frame if original_center_frame is not None else report["departure_candidate_index"]
    if anchor is None:
        anchor = len(report["frames"]) // 2
    sample_indices = list(range(max(0, anchor - 4), min(len(report["frames"]), anchor + 5)))
    if original_center_frame is not None and (
        sum(manifest["frames"][index]["size"] for index in sample_indices) > MAX_COMPACT_ORIGINAL_BYTES
    ):
        raise ValueError("Selected original window exceeds 36 MiB; use the original frame interval export instead")
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("analysis.json", json.dumps(report, separators=(",", ":"), allow_nan=False))
        archive.writestr("observations.csv", table.getvalue())
        archive.writestr("contact-sheet-index.json", json.dumps({
            "frames": sample_indices,
            "selection": "selected_frame_neighborhood" if original_center_frame is not None
            else "departure_candidate_neighborhood" if report["departure_candidate_index"] is not None
            else "recording_midpoint_no_departure_candidate",
        }))
        thumbnails = []
        originals = []
        for number in sample_indices:
            entry = manifest["frames"][number]
            payload = read_payload(stream, entry)
            if original_center_frame is not None:
                filename = f"original/{number:05}.bin"
                archive.writestr(filename, payload)
                originals.append({key: value for key, value in entry.items() if key != "offset"} | {"file": filename})
            raster = decode_recorded_luma(payload, manifest["mode"])
            image = cv.cvtColor(raster, cv.COLOR_GRAY2BGR)
            observation = report["frames"][number]
            ball = observation["ball"]
            if ball:
                cv.circle(image, (round(ball["x"]), round(ball["y"])), round(ball["radius"]), (0, 255, 0), 2)
            for x, y in observation["marker_candidates"] or ():
                cv.circle(image, (round(x), round(y)), 5, (0, 255, 255), 1)
            scale = min(320 / image.shape[1], 240 / image.shape[0])
            thumbnail = cv.resize(image, (max(1, round(image.shape[1] * scale)),
                                          max(1, round(image.shape[0] * scale))), interpolation=cv.INTER_AREA)
            cv.putText(thumbnail, str(number), (5, 18), cv.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1)
            ok, png = cv.imencode(".png", thumbnail)
            if ok:
                archive.writestr(f"annotated/{number:05}.png", png.tobytes())
                thumbnails.append(thumbnail)
        if thumbnails:
            blank = np.zeros_like(thumbnails[0])
            while len(thumbnails) % 3:
                thumbnails.append(blank)
            sheet = np.vstack([np.hstack(thumbnails[i:i + 3]) for i in range(0, len(thumbnails), 3)])
            ok, png = cv.imencode(".png", sheet)
            if ok:
                archive.writestr("contact-sheet.png", png.tobytes())
        if original_center_frame is not None:
            archive.writestr("original-window.json", json.dumps({
                "schema": "openflight-original-analysis-window-v1",
                "source_recording": shot_metadata(manifest),
                "selected_frame_index": original_center_frame,
                "complete_original_recording": False,
                "frames": originals,
            }, separators=(",", ":"), allow_nan=False))
    buffer.seek(0)
    return buffer
