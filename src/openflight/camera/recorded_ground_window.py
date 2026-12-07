"""Read-only evidence producer for ground replay from a finalized recording."""

from hashlib import sha256

from .continuous_recording import MAX_FRAMES, read_payload
from .ground_replay_evidence import GroundFrameOrigin, analyze_ground_replay
from .recording_observations import decode_recorded_luma

_MAX_WINDOW = 32


def _index(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _window(manifest, first, last):
    frames = manifest.get("frames")
    recording_id = manifest.get("id")
    if manifest.get("state") != "complete" or not isinstance(recording_id, str) or not recording_id:
        raise ValueError("Ground replay requires a completed, identified original recording")
    if (not _index(first) or not _index(last) or not isinstance(frames, list)
            or not 0 <= first < last < len(frames) <= MAX_FRAMES or last - first >= _MAX_WINDOW):
        raise ValueError(f"Choose 2–{_MAX_WINDOW} consecutive saved ground-replay frames")
    if any(not _index(entry.get("index")) or entry["index"] != i
           for i, entry in enumerate(frames)):
        raise ValueError("Recording frame indices are not consecutive original indices")
    return frames


def _delivery(entry, *, window_start):
    sample = entry.get("driver_sample")
    discontinuity = sample.get("discontinuity") if isinstance(sample, dict) else None
    # The flag describes the boundary *before* this sample. At the
    # first selected frame that boundary is outside the replay evidence.
    if discontinuity is not False and not (window_start and discontinuity is True):
        raise ValueError("Ground replay needs known uninterrupted driver delivery evidence")
    sequence = sample.get("delivery_sequence")
    if not _index(sequence):
        raise ValueError("Ground replay needs original driver delivery sequence")
    receipt = sample.get("python_received_sha256")
    if receipt is not None and receipt != entry["sha256"]:
        raise ValueError("Ground replay payload and Python receipt hashes disagree")
    return sequence


def read_ground_original_window(stream, manifest, first, last):
    """Use verified payload bytes and decoded luma, never timestamps or preview pixels.

    Duplicate references point to the earliest prior occurrence of either
    full payload or luminance in the same recording. Scan the actual
    recording, not only the selected replay window, without retaining its
    images. The caller must separately qualify any pose or physical reference.
    """
    frames = _window(manifest, first, last)
    mode = manifest["mode"]
    shape = mode["height"], mode["width"]
    payload_first, luminance_first = {}, {}
    selected = []
    for index, entry in enumerate(frames):
        image = decode_recorded_luma(read_payload(stream, entry), mode)
        if image.shape != shape:
            raise ValueError("Ground replay luminance dimensions disagree with the native mode")
        luma = sha256(image.tobytes()).hexdigest()
        payload = entry["sha256"]
        prior_payload = payload_first.setdefault(payload, index)
        prior_luma = luminance_first.setdefault(luma, index)
        prior = min(prior_payload, prior_luma)
        if first <= index <= last:
            selected.append(GroundFrameOrigin(
                manifest["id"], index, _delivery(entry, window_start=index == first), payload, luma,
                prior if prior < index else None,
            ))
    return tuple(selected)


def review_recorded_ground_replay(  # pylint: disable=too-many-arguments
    stream, manifest, bracket, *, reference, sole_vertices_mm, poses
):
    """Run the existing conditional model on verified origins and independently bound poses."""
    if not isinstance(bracket, (list, tuple)) or len(bracket) != 2:
        raise ValueError("Supply the inclusive original frame window")
    original_window = read_ground_original_window(stream, manifest, *bracket)
    return analyze_ground_replay(reference, sole_vertices_mm, original_window, poses)
