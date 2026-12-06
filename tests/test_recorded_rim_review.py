"""Paired saved-raster workflow against the real local route (synthetic fixtures)."""

import json
from base64 import b64decode
from hashlib import sha256

import cv2 as cv
import numpy as np
import pytest
from test_real_shot_metric_history import local_review  # noqa: F401


def _setup(fixture, *, native=False):
    _, path, call, original_request = fixture
    rasters = [np.full((120, 180), 28, np.uint8) for _ in range(2)]
    cv.circle(rasters[0], (105, 57), 19, 164, -1)
    cv.circle(rasters[1], (110, 57), 19, 164, -1)
    metadata_path = path / "recording.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    mode = {"width": 180, "height": 120, "pixel_format": "GRAY8"}
    if native:
        mode.update(pixel_format="NV12", format=2, numerator=210, denominator=1)
        metadata["source"] = "native_camera_diagnostic"
    metadata_path.write_text(json.dumps({**metadata, "mode": mode}), encoding="utf-8")

    payloads = [raster.tobytes() + (bytes([128]) * (raster.size // 2) if native else b"")
                for raster in rasters]
    hashes = [sha256(payload).hexdigest() for payload in payloads]
    (path / "frames.bin").write_bytes(b"".join(payloads))
    (path / "frames.jsonl").write_text("".join(
        json.dumps({"index": index, "offset": index * len(payload), "size": len(payload), "sha256": digest})
        + "\n" for index, (payload, digest) in enumerate(zip(payloads, hashes))
    ), encoding="utf-8")
    request = {
        "id": original_request["id"], "mode": mode, "indexes": [0, 1],
        "frame_sha256": hashes, "thresholds": [70, 100, 132], "radius_range_px": [16, 22],
        "clip_level": 230, "independent_roi_xyxy": [[62, 16, 151, 97], [65, 16, 154, 97]],
    }
    return call, request, path, rasters


@pytest.mark.parametrize("native", (False, True))
def test_pair_uses_original_luma_without_creating_a_metric_review(local_review, native):  # noqa: F811
    call, request, _, rasters = _setup(local_review, native=native)
    if native:
        assert call("continuous-rim-review", request, desktop=False).status_code == 403
    response = call("continuous-rim-review", request)
    assert response.status_code == 200, response.json
    pair = response.json
    assert pair["status"] == "pair_candidates_only"
    assert not pair["physically_validated"] and not pair["sensor_contact_time_known"]
    assert pair["mode"] == request["mode"]
    assert [row["sha256"] for row in pair["endpoints"]] == request["frame_sha256"]
    for row, raster in zip(pair["endpoints"], rasters):
        decoded = cv.imdecode(np.frombuffer(b64decode(row["original_png_base64"]), np.uint8), cv.IMREAD_GRAYSCALE)
        np.testing.assert_array_equal(decoded, raster)
        assert row["status"] == "candidate_requires_optical_review"
        assert len(row["samples_xy_px"]) == 32
        assert "ball_pixel_evidence" not in row
    assert call("continuous-metric-history").json["shots"] == []


def test_pair_withholds_one_cropped_roi_without_filling_missing_pixels(local_review):  # noqa: F811
    call, request, _, _ = _setup(local_review)
    request["independent_roi_xyxy"][1][2] = 120
    result = call("continuous-rim-review", request).json
    assert result["status"] == "pair_withheld"
    first, second = result["endpoints"]
    assert len(first["samples_xy_px"]) == 32
    assert second["reason"] and second["samples_xy_px"] == []


@pytest.mark.parametrize(("key", "value", "reason"), [
    ("mode", {"width": 320, "height": 240}, "mode"),
    ("frame_sha256", ["0" * 64, "1" * 64], "hashes"),
    ("indexes", [1, 0], "adjacent"),
    ("independent_roi_xyxy", [[-1, 0, 100, 120]] * 2, "inside"),
])
def test_wrong_mode_indexes_hash_or_roi_are_rejected(local_review, key, value, reason):  # noqa: F811
    call, request, _, _ = _setup(local_review)
    response = call("continuous-rim-review", {**request, key: value})
    assert response.status_code == 422 and reason in response.json["error"]


def test_saved_payload_tampering_precedes_contour_review(local_review):  # noqa: F811
    call, request, path, _ = _setup(local_review)
    with (path / "frames.bin").open("r+b") as stream:
        stream.write(b"!")  # first frame no longer matches original index SHA-256
    response = call("continuous-rim-review", request)
    assert response.status_code == 422 and "SHA-256" in response.json["error"]


def test_distinct_native_payload_hashes_do_not_hide_duplicate_luminance(local_review):  # noqa: F811
    call, request, path, rasters = _setup(local_review, native=True)
    payloads = [rasters[0].tobytes() + bytes([code]) * (rasters[0].size // 2) for code in (127, 129)]
    (path / "frames.bin").write_bytes(b"".join(payloads))
    index_path = path / "frames.jsonl"
    lines = [json.loads(line) for line in index_path.read_text(encoding="utf-8").splitlines()]
    hashes = [sha256(payload).hexdigest() for payload in payloads]
    index_path.write_text("".join(
        json.dumps({**line, "sha256": digest}) + "\n" for line, digest in zip(lines, hashes)
    ), encoding="utf-8")
    response = call("continuous-rim-review", {**request, "frame_sha256": hashes})
    assert response.status_code == 422 and "identical original luminance" in response.json["error"]


def test_known_occlusion_retains_visible_original_partial_samples_without_metric_write(local_review):  # noqa: F811
    call, data, path, rasters = _setup(local_review)
    rasters[0][16:97, 117:151] = 196
    payloads = [image.tobytes() for image in rasters]
    hashes = [sha256(payload).hexdigest() for payload in payloads]
    (path / "frames.bin").write_bytes(b"".join(payloads))
    (path / "frames.jsonl").write_text("".join(
        json.dumps({"index": index, "offset": index * len(payload), "size": len(payload), "sha256": digest}) + "\n"
        for index, (payload, digest) in enumerate(zip(payloads, hashes))
    ), encoding="utf-8")
    data["frame_sha256"] = hashes
    assert call("continuous-rim-review", data).json["status"] == "pair_withheld"
    data["partial_endpoints"] = [
        {"center_radius_px": [105, 57, 19], "occlusion_xyxy": [117, 16, 151, 97], "confirmed_visible_occluder": True},
        None,
    ]
    reply = call("continuous-rim-review", data)
    assert reply.status_code == 200, reply.json
    result = reply.json
    assert result["status"] == "pair_candidates_only"
    assert result["physically_validated"] is result["sensor_contact_time_known"] is False
    partial, intact = result["endpoints"]
    assert partial["status"] == "partial_candidate_requires_optical_review"
    assert intact["status"] == "candidate_requires_optical_review"
    assert partial["supported_angular_span_deg"] >= 210
    assert all(x < 117 and rasters[0][y, x] == 164 for x, y in partial["samples_xy_px"])
    refined = partial["partial_subpixel_comparison"]
    assert refined["status"] == "interpolated_visible_edges_only"
    assert refined["supported_angular_span_deg"] >= 210
    assert "partial_subpixel_comparison" not in intact
    assert [row["inside_xy_px"] for row in refined["edges"]] == partial["samples_xy_px"]
    for row in refined["edges"]:
        inner, outer, middle = (np.array(row[name]) for name in (
            "inside_xy_px", "outside_xy_px", "interpolated_xy_px",
        ))
        assert inner[0] < 117 and outer[0] < 117
        assert np.all(np.minimum(inner, outer) <= middle)
        assert np.all(middle <= np.maximum(inner, outer))
    assert "ball_pixel_evidence" not in partial
    assert call("continuous-metric-history").json["shots"] == []


@pytest.mark.parametrize(("setting", "value", "reason"), [
    ("confirmed_visible_occluder", False, "Confirm"),
    ("occlusion_xyxy", [0, 0, 180, 120], "inside"),
    ("center_radius_px", [105, True, 19], "finite"),
])
def test_partial_review_requires_known_occlusion_and_independent_geometry(local_review, setting, value, reason):  # noqa: F811
    call, data, _, _ = _setup(local_review)
    option = {"center_radius_px": [105, 57, 19], "occlusion_xyxy": [117, 16, 151, 97], "confirmed_visible_occluder": True}
    data["partial_endpoints"] = [{**option, setting: value}, None]
    response = call("continuous-rim-review", data)
    assert response.status_code == 422 and reason in response.json["error"]
