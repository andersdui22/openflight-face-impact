"""A saved native content window is not a sensor-timing measurement."""

import json
from hashlib import sha256
from io import BytesIO

import pytest
from test_real_shot_metric_history import local_review  # noqa: F401

from openflight.camera.recorded_luma_window import review_recorded_luma_window


def _setup(path, recording_id):
    luma = bytes([0, 1, 1, 90])
    second_luma = bytes([32, 1, 1, 210])
    a, b, c = luma + b"ab", luma + b"cd", second_luma + b"ef"
    payloads = [a, b, b, c, a]
    entries = [
        {
            "index": index,
            "size": len(payload),
            "offset": index * 6,
            "sha256": sha256(payload).hexdigest(),
            "host_timestamp_ns": tick,
            "driver_sample": {
                "delivery_sequence": sequence,
                "sample_time_100ns": 999999,
                "native_callback_qpc_ticks": [0, 5_000, 10_000, 170_000, 171_000][index],
                "qpc_frequency_hz": 10_000_000,
            },
        }
        for index, (payload, tick, sequence) in enumerate(
            zip(
                payloads,
                [0, 5_000_000, 5_000_000, 15_000_000, 20_000_000],
                [1, 2, 3, 5, 6],
                strict=True,
            )
        )
    ]
    metadata_path = path / "recording.json"
    manifest = json.loads(metadata_path.read_text(encoding="utf-8"))
    manifest.update(
        source="native_camera_diagnostic",
        mode={
            "width": 2,
            "height": 2,
            "pixel_format": "NV12",
            "format": 2,
            "numerator": 210,
            "denominator": 1,
        },
    )
    metadata_path.write_text(json.dumps(manifest), encoding="utf-8")
    (path / "frames.bin").write_bytes(b"".join(payloads))
    (path / "frames.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in entries), encoding="utf-8"
    )
    return entries, {"id": recording_id, "first": 0, "last": 4}


def test_native_luma_window_separates_payloads_pixels_deliveries_and_timing(local_review):  # noqa: F811
    archive, path, call, initial = local_review
    _, request = _setup(path, initial["id"])
    originals = {item.name: item.read_bytes() for item in path.iterdir()}
    assert call("continuous-luma-window", request, desktop=False).status_code == 403
    response = call("continuous-luma-window", request)
    assert response.status_code == 200, response.json
    result = response.json
    assert (
        result["frames"] == 5
        and result["unique_payloads"] == 3
        and result["unique_luma_rasters"] == 2
    )
    assert result["longest_identical_luma_run"] == [0, 2]
    assert result["luma_code_0_or_1_fraction"] == pytest.approx(14 / 20)
    assert result["skipped_delivery_numbers"] == 1
    assert result["host_delivery"] == {
        "rate_per_second": 200,
        "max_interval_ms": 10,
        "median_interval_ms": 5,
        "zero_intervals": 1,
    }
    assert result["native_timing"]["sample_clock"] == {
        "intervals": 4,
        "median_interval_ms": 0,
        "max_interval_ms": 0,
        "shared_timestamps": 4,
        "nonzero_under_1_ms": 0,
        "at_least_10_ms": 0,
    }
    assert result["native_timing"]["callback_clock"] == {
        "intervals": 4,
        "median_interval_ms": 0.5,
        "max_interval_ms": 16,
        "shared_timestamps": 0,
        "nonzero_under_1_ms": 3,
        "at_least_10_ms": 1,
    }
    assert result["sensor_timing_verified"] is False
    assert result["luma_source"] == "original_unscaled_luma"
    assert not archive.exists()
    assert {item.name: item.read_bytes() for item in path.iterdir()} == originals


def test_window_omits_host_metrics_for_decreasing_ticks_and_single_frames(local_review):  # noqa: F811
    _, path, call, initial = local_review
    _, request = _setup(path, initial["id"])
    index_path = path / "frames.jsonl"
    rows = [json.loads(line) for line in index_path.read_text(encoding="utf-8").splitlines()]
    rows[3]["host_timestamp_ns"] = 1
    rows[3]["driver_sample"] = None
    index_path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    result = call("continuous-luma-window", request).json
    assert result["host_delivery"] is None and result["skipped_delivery_numbers"] is None
    assert result["native_timing"] == {"sample_clock": None, "callback_clock": None}
    assert call("continuous-luma-window", {**request, "first": 4}).json["host_delivery"] is None


@pytest.mark.parametrize("frequency", [None, 0, True, 3_000_000])
def test_callback_needs_a_consistent_valid_frequency(local_review, frequency):  # noqa: F811
    _, path, call, initial = local_review
    entries, request = _setup(path, initial["id"])
    entries[1]["driver_sample"]["qpc_frequency_hz"] = frequency
    (path / "frames.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in entries), encoding="utf-8"
    )
    result = call("continuous-luma-window", request).json
    assert result["native_timing"]["sample_clock"]["shared_timestamps"] == 4
    assert result["native_timing"]["callback_clock"] is None
    assert result["host_delivery"]["zero_intervals"] == 1


@pytest.mark.parametrize("first,last", [(False, 3), (0, 5), (4, 3), (-1, 4), (0, 41)])
def test_wrong_or_oversized_windows_are_rejected(local_review, first, last):  # noqa: F811
    _, path, call, initial = local_review
    _, request = _setup(path, initial["id"])
    response = call("continuous-luma-window", {**request, "first": first, "last": last})
    assert response.status_code == 422 and "consecutive" in response.json["error"]


def test_corrupt_bytes_fail_the_original_payload_check(local_review):  # noqa: F811
    _, path, call, initial = local_review
    _, request = _setup(path, initial["id"])
    with (path / "frames.bin").open("r+b") as output:
        output.write(b"!")
    response = call("continuous-luma-window", request)
    assert response.status_code == 422 and "SHA-256" in response.json["error"]


def test_previous_equal_luma_outside_window_is_not_counted():
    a, b = b"\x00", b"\x01"
    frames = [
        {"index": index, "sha256": sha256(payload).hexdigest(), "size": 1, "offset": index}
        for index, payload in enumerate([a, a, b, b, a])
    ]
    result = review_recorded_luma_window(
        BytesIO(a + a + b + b + a),
        {
            "id": "test",
            "frames": frames,
            "mode": {"width": 1, "height": 1, "pixel_format": "GRAY8"},
        },
        {"first": 2, "last": 4},
    )
    assert result["longest_identical_luma_run"] == [2, 3] and result["unique_luma_rasters"] == 2
