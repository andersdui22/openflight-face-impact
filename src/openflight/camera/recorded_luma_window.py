"""Measure saved original luma and host delivery without running tracking."""

from hashlib import sha256
from statistics import median

import numpy as np

from .continuous_recording import read_payload
from .recording_observations import decode_recorded_luma

MAX_WINDOW_FRAMES = 41


def _nonnegative_integer(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _window(manifest, data):
    frames = manifest["frames"]
    first, last = data.get("first"), data.get("last")
    if (
        not _nonnegative_integer(first)
        or not _nonnegative_integer(last)
        or not 0 <= first <= last < len(frames)
        or last - first + 1 > MAX_WINDOW_FRAMES
    ):
        raise ValueError(f"Select up to {MAX_WINDOW_FRAMES} consecutive saved frames")
    entries = frames[first : last + 1]
    if [row["index"] for row in entries] != list(range(first, last + 1)):
        raise ValueError("Selected frame indices do not match the saved index")
    return entries


def _host_delivery(entries):
    ticks = [row.get("host_timestamp_ns") for row in entries]
    if len(ticks) < 2 or any(not _nonnegative_integer(tick) for tick in ticks):
        return None
    intervals = [right - left for left, right in zip(ticks, ticks[1:])]
    if min(intervals) < 0 or ticks[0] == ticks[-1]:
        return None
    return {
        "rate_per_second": len(intervals) * 1e9 / (ticks[-1] - ticks[0]),
        "median_interval_ms": median(intervals) / 1e6,
        "max_interval_ms": max(intervals) / 1e6,
        "zero_intervals": intervals.count(0),
    }


def _skipped_delivery_numbers(entries):
    numbers = [(row.get("driver_sample") or {}).get("delivery_sequence") for row in entries]
    if len(numbers) < 2 or any(not _nonnegative_integer(number) for number in numbers):
        return None
    differences = [right - left for left, right in zip(numbers, numbers[1:])]
    return sum(value - 1 for value in differences) if min(differences) > 0 else None


def _native_intervals(samples, field, ticks_per_second):
    ticks = [row.get(field) for row in samples]
    if len(ticks) < 2 or any(not _nonnegative_integer(tick) for tick in ticks):
        return None
    intervals = [right - left for left, right in zip(ticks, ticks[1:])]
    if min(intervals) < 0:
        return None
    scale = 1000 / ticks_per_second
    return {
        "intervals": len(intervals),
        "median_interval_ms": median(intervals) * scale,
        "max_interval_ms": max(intervals) * scale,
        "shared_timestamps": intervals.count(0),
        "nonzero_under_1_ms": sum(0 < delta * 1000 < ticks_per_second for delta in intervals),
        "at_least_10_ms": sum(delta * 100 >= ticks_per_second for delta in intervals),
    }


def _native_timing(entries):
    samples = [row.get("driver_sample") or {} for row in entries]
    frequencies = [sample.get("qpc_frequency_hz") for sample in samples]
    clock = frequencies[0]
    if not _nonnegative_integer(clock) or not clock or any(
        type(frequency) is not int or frequency != clock for frequency in frequencies
    ):
        clock = None
    return {
        "sample_clock": _native_intervals(samples, "sample_time_100ns", 10_000_000),
        "callback_clock": _native_intervals(samples, "native_callback_qpc_ticks", clock) if clock else None,
    }


def _longest_equal_luma(hashes, first):
    longest = (first, first)
    start = first
    for index in range(1, len(hashes)):
        stop = first + index
        if hashes[index] != hashes[index - 1]:
            start = stop
        elif stop - start > longest[1] - longest[0]:
            longest = (start, stop)
    return list(longest) if longest[0] != longest[1] else None


def review_recorded_luma_window(stream, manifest, data):
    """Use hash-checked originals, preserving native code levels before display conversion."""
    entries = _window(manifest, data)
    mode = manifest["mode"]
    luma_hashes = []
    floor_pixels = image_pixels = 0
    for entry in entries:
        luma = decode_recorded_luma(read_payload(stream, entry), mode)
        luma_hashes.append(sha256(luma.tobytes()).digest())
        floor_pixels += int(np.count_nonzero(luma <= 1))
        image_pixels += luma.size
    return {
        "schema": "openflight-recorded-luma-window-v1",
        "recording_id": manifest["id"],
        "first": entries[0]["index"],
        "last": entries[-1]["index"],
        "frames": len(entries),
        "unique_payloads": len({entry["sha256"] for entry in entries}),
        "unique_luma_rasters": len(set(luma_hashes)),
        "longest_identical_luma_run": _longest_equal_luma(luma_hashes, entries[0]["index"]),
        "luma_code_0_or_1_fraction": floor_pixels / image_pixels,
        "luma_source": "decoded_mjpg_gray" if mode.get("format") == 3 else "original_unscaled_luma",
        "host_delivery": _host_delivery(entries),
        "native_timing": _native_timing(entries),
        "skipped_delivery_numbers": _skipped_delivery_numbers(entries),
        "sensor_timing_verified": False,
    }
