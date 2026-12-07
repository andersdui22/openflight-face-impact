"""Bind a stationary rim review to a tracked address and native originals."""

from dataclasses import dataclass
from hashlib import sha256
from math import hypot, isfinite

from .multiframe_optical_rim import StationaryRimReview, review_stationary_rim
from .real_shot_live_metric import _native_delivery_sequence
from .real_shot_live_optical import _rim_search

# pylint: disable=protected-access

_ADDRESS_COUNT = 3
_MAX_ADDRESS_LOOKBACK = 8


@dataclass(frozen=True)
class NativeStationaryAddressReview:
    """A repeatable address contour with delivery receipts, not an impact endpoint."""

    frame_indexes: tuple[int, ...]
    delivery_sequences: tuple[int, ...]
    original_luma_sha256: tuple[str, ...]
    rim: StationaryRimReview
    thresholds: tuple[int, int, int]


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
    indexes = (*window, before)
    sequences = tuple(_native_delivery_sequence(frames[index]) for index in indexes)
    if any(b != a + 1 for a, b in zip(sequences, sequences[1:])):
        raise ValueError("Address review needs consecutive Media Foundation delivery")
    images = tuple(frames[index].image for index in indexes)
    hashes = tuple(sha256(image.tobytes()).hexdigest() for image in images)
    if hashes[-1] in hashes[:-1]:
        raise ValueError("Address and departure originals share identical luminance")
    if len(set(hashes)) != len(hashes):
        raise ValueError("Address or bridge frames contain identical original luminance")
    return images[:-1], sequences[:-1], hashes[:-1]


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


@dataclass(frozen=True)
class _AddressSearch:
    center: tuple[float, float]
    radius: float
    thresholds: tuple[int, int, int] | None
    clip_level: int


def _review_stationary_span(observations, report, start, before, search):
    # The uninterrupted bridge is checked but contributes no rim pixels.
    bridge = tuple(range(start, before))
    images, sequences, hashes = _window_frames(observations, bridge, before)
    _check_address_tracks(report, bridge, search.center, search.radius)
    images = images[:_ADDRESS_COUNT]
    thresholds = search.thresholds
    if thresholds is None:
        thresholds = _stable_live_levels(images, search.center, search.radius, search.clip_level)
    rim = review_stationary_rim(
        images, center_xy_px=search.center, radius_px=search.radius,
        thresholds=thresholds, clip_level=search.clip_level,
    )
    return NativeStationaryAddressReview(
        bridge[:_ADDRESS_COUNT], sequences[:_ADDRESS_COUNT], hashes[:_ADDRESS_COUNT],
        rim, tuple(thresholds),
    )


def review_native_stationary_address(  # pylint: disable=too-many-arguments
    observations, report, shot, *, thresholds=None, clip_level=250, allow_earlier=False,
):
    """Review repeatable address evidence without substituting a departure rim.

    Default: the three consecutive originals before the last stationary
    departure frame. Opt-in Replay can use the nearest earlier triplet
    with a continuous directly observed bridge and the same lock.
    Neither endpoint contributes rim pixels or certifies sensor time.
    """
    before, after = shot["departure_bracket_indexes"]
    if after != before + 1:
        raise ValueError("Departure endpoints must be adjacent")
    start = before - _ADDRESS_COUNT
    lock = shot.get("lock_frame_index")
    if start < 0 or lock is None or not 0 <= lock <= start:
        raise ValueError("A prior tracker lock and three address frames are required")
    center = tuple(shot["ball_lock_px"])
    radius = shot["ball_lock_radius_px"]
    if len(center) != 2 or not all(isfinite(x) for x in (*center, radius)) or radius <= 0:
        raise ValueError("Invalid stationary lock geometry")
    observations = tuple(observations) if allow_earlier else observations
    search = _AddressSearch(center, radius, thresholds, clip_level)
    try:
        return _review_stationary_span(
            observations, report, start, before, search,
        )
    except ValueError as immediate_error:
        if not allow_earlier:
            raise
        for earlier in range(start - 1, max(lock, before - _MAX_ADDRESS_LOOKBACK) - 1, -1):
            try:
                return _review_stationary_span(
                    observations, report, earlier, before, search,
                )
            except ValueError:
                continue
        raise ValueError(
            f"No earlier stationary block qualified: {immediate_error}"
        ) from immediate_error



def _stable_live_levels(images, center, radius, clip):
    # Use common levels lying inside all three independently qualified
    # contrast bands, rather than normalizing/filling any pixels.
    ball = dict(zip(("x", "y"), center, strict=True))
    levels = [_rim_search(image, ball, radius)[-2] for image in images]
    low = max(row[0] for row in levels)
    high = min(row[2] for row in levels)
    if high - low < 2 or high >= clip:
        raise ValueError("Stationary originals do not share reliable optical contrast levels")
    return low, (low + high) // 2, high
