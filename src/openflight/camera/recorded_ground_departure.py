"""Recompute optical departure evidence separately from the replay club model."""

from types import SimpleNamespace

import cv2 as cv
import numpy as np

from .continuous_recording import read_payload
from .ground_departure_order import compare_ground_to_ball_departure
from .ground_replay_evidence import _window_issue
from .live_address_ball import stationary_ball_contradicts_departure
from .live_ball_occlusion import unsupported_ball_occlusion
from .native_replay_detector import saved_detector_settings
from .real_shot_live_optical import live_optical_rim
from .real_shot_tracking import RealShotTracker
from .recording_observations import decode_recorded_luma

# pylint: disable=protected-access,no-member


def _supported_departure(report, observations):
    shots = report["shots"]
    if len(shots) != 1:
        return None
    shot = shots[0]
    bracket = shot["departure_bracket_indexes"]
    before, after = bracket
    confirm = shot["departure_confirmed_index"]
    lock = shot["lock_frame_index"]
    if after != before + 1 or confirm != after + 1 or lock is None or lock >= before:
        return None
    frames = {row["index"]: row for row in report["frames"]}
    images = {index: frame.image for index, frame, _ in observations}
    if any(frames[index]["ball_source"] != "configured" for index in (before, after, confirm)):
        return None
    try:
        for index in (before, after, confirm):
            live_optical_rim(images[index], frames[index]["ball"], shot["ball_lock_radius_px"])
    except (ValueError, cv.error, np.linalg.LinAlgError):
        return None
    if (stationary_ball_contradicts_departure(observations, report, shot, bracket)
            or unsupported_ball_occlusion(observations, report, shot, bracket)):
        return None
    return before, after


def _automatic_departure_receipt(manifest, origins):
    event = manifest.get("automatic_shot")
    settings = saved_detector_settings(event)
    bracket = event.get("replay_departure_bracket_indexes")
    confirm = event.get("replay_confirmation_frame_index")
    if not isinstance(bracket, list) or len(bracket) != 2 or any(
        not isinstance(i, int) or isinstance(i, bool) for i in (*bracket, confirm)
    ):
        raise ValueError("The automatic shot departure receipt is incomplete")
    before, after = bracket
    frame_indexes = {origin.frame_index for origin in origins}
    if after != before + 1 or confirm != after + 1 or not {before, after, confirm} <= frame_indexes:
        raise ValueError("The automatic shot departure receipt must match this original window")
    return settings, (before, after)


def ground_ball_departure_sources(stream, manifest, origins):
    """Return original receipts for an independently corroborated ball departure."""
    if len(origins) < 5 or _window_issue(origins) is not None:
        return None
    settings, expected = {}, None
    if manifest.get("capture_purpose") == "automatic_shot_window" or "automatic_shot" in manifest:
        try:
            settings, expected = _automatic_departure_receipt(manifest, origins)
        except ValueError:
            return None
    tracker = RealShotTracker(**settings)
    observations = []
    for origin in origins:
        i = origin.frame_index
        entry = manifest["frames"][i]
        image = decode_recorded_luma(read_payload(stream, entry), manifest["mode"])
        tracker.observe_image(image, i, detect_clubhead=False)
        observations.append((i, SimpleNamespace(image=image), False))
    bracket = _supported_departure(tracker.report(), observations)
    if bracket is None or (expected is not None and bracket != expected):
        return None
    by_index = {origin.frame_index: origin for origin in origins}
    return tuple(by_index[i] for i in bracket)


def review_ground_departure_order(stream, manifest, origins, first_contact):
    """Only compare separately corroborated trajectory and modeled crossing sources.

    Uses original delivery/frame order, not interpolated contact times. Reuse the
    production contour and false-departure guards without changing shot settings.
    """
    by_index = {origin.frame_index: origin for origin in origins}
    crossing = first_contact.frame_bracket
    crossing_sources = (
        tuple(by_index[i] for i in crossing)
        if crossing and all(i in by_index for i in crossing) else None
    )
    departure_sources = (
        ground_ball_departure_sources(stream, manifest, origins)
        if first_contact.status == "estimated" else None
    )
    return compare_ground_to_ball_departure(
        first_contact, verified_window=origins, crossing_sources=crossing_sources,
        observed_departure_sources=departure_sources,
    )
