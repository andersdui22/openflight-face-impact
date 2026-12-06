"""Bind a stationary rim review to a tracked address and native originals."""

from dataclasses import dataclass
from hashlib import sha256
from math import hypot, isfinite

from .multiframe_optical_rim import StationaryRimReview, review_stationary_rim
from .real_shot_live_metric import _native_delivery_sequence

# pylint: disable=protected-access

_ADDRESS_COUNT = 3


@dataclass(frozen=True)
class NativeStationaryAddressReview:
    """A repeatable address contour with delivery receipts, not an impact endpoint."""

    frame_indexes: tuple[int, ...]
    delivery_sequences: tuple[int, ...]
    original_luma_sha256: tuple[str, ...]
    rim: StationaryRimReview


def _window_frames(observations, window, before):
    required = set(window) | {before}
    frames = {}
    for index, frame, duplicate in observations:
        if index not in required:
            continue
        if duplicate or index in frames:
            raise ValueError("Address review needs distinct original frames")
        frames[index] = frame
    if set(frames) != required:
        raise ValueError("Address review needs all adjacent original frames")
    sequences = tuple(_native_delivery_sequence(frames[index]) for index in (*window, before))
    if any(b != a + 1 for a, b in zip(sequences, sequences[1:])):
        raise ValueError("Address review needs consecutive Media Foundation delivery")
    return tuple(frames[index].image for index in window), sequences[:-1]


def _check_address_tracks(report, window, center, radius):
    supported = set()
    for row in report["frames"]:
        index = row["index"]
        if index not in window:
            continue
        ball = row["ball"]
        if (row["duplicate"] or index in supported or ball is None
                or row["ball_source"] not in ("configured", "dim_ir")):
            raise ValueError("All address images need one directly localized ball")
        displacement = hypot(ball["x"] - center[0], ball["y"] - center[1])
        if not (displacement <= max(1.0, min(3.0, radius * 0.15))
                and 0.85 <= ball["radius"] / radius <= 1.15):
            raise ValueError("Address frames disagree with the stationary tracker lock")
        supported.add(index)
    if supported != set(window):
        raise ValueError("All address images need one directly localized ball")


def review_native_stationary_address(observations, report, shot, *, thresholds, clip_level):
    """Review repeatable address evidence without substituting a departure rim.

    Uses the three consecutive originals before the earlier departure
    endpoint. Neither endpoint contributes luma pixels. Absolute sensor
    time, physical stationarity and depth are not inferred.
    """
    before, after = shot["departure_bracket_indexes"]
    if after != before + 1:
        raise ValueError("Departure endpoints must be adjacent")
    window = tuple(range(before - _ADDRESS_COUNT, before))
    lock = shot.get("lock_frame_index")
    if window[0] < 0 or lock is None or not 0 <= lock <= window[0]:
        raise ValueError("A prior tracker lock and three address frames are required")
    center = tuple(shot["ball_lock_px"])
    radius = shot["ball_lock_radius_px"]
    if len(center) != 2 or not all(isfinite(x) for x in (*center, radius)) or radius <= 0:
        raise ValueError("Invalid stationary lock geometry")
    images, sequences = _window_frames(observations, window, before)
    _check_address_tracks(report, window, center, radius)
    rim = review_stationary_rim(
        images, center_xy_px=center, radius_px=radius,
        thresholds=thresholds, clip_level=clip_level,
    )
    hashes = tuple(sha256(image.tobytes()).hexdigest() for image in images)
    return NativeStationaryAddressReview(window, sequences, hashes, rim)
