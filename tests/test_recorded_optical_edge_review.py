"""Exercise the advisory optical edge action against original synthetic rasters."""

import json
from hashlib import sha256

import pytest
from test_real_shot_metric_history import local_review  # noqa: F401
from test_recorded_rim_review import _setup


def _address_recording(fixture, *, repeat_luma=False, core_only=False):
    call, previous, path, rasters = _setup(fixture, native=True)
    still = rasters[0].copy()
    if not repeat_luma:
        still[57, 105 if core_only else 124] += 1
    payloads = [image.tobytes() + bytes([128 + i]) * (image.size // 2)
                for i, image in enumerate((rasters[0], still))]
    hashes = [sha256(payload).hexdigest() for payload in payloads]
    (path / "frames.bin").write_bytes(b"".join(payloads))
    (path / "frames.jsonl").write_text("".join(
        json.dumps({"index": i, "offset": i * len(payload), "size": len(payload), "sha256": digest}) + "\n"
        for i, (payload, digest) in enumerate(zip(payloads, hashes))
    ), encoding="utf-8")
    return call, {
        "id": previous["id"], "mode": previous["mode"], "first_index": 0, "frame_sha256": hashes,
        "center_xy_px": [105, 57], "radius_px": 19, "stationary_confirmed": True,
    }


def test_use_distinct_original_rasters_for_diagnostic_only(local_review):  # noqa: F811
    call, request = _address_recording(local_review)
    assert call("continuous-optical-edge-review", request, desktop=False).status_code == 403
    reply = call("continuous-optical-edge-review", request)
    assert reply.status_code == 200, reply.json
    result = reply.json
    assert result["status"] == "diagnostic_only"
    assert result["frame_indexes"] == [0, 1]
    assert result["frame_sha256"] == request["frame_sha256"]
    assert result["frame_count"] == 2
    assert len(result["sectors"]) == 24
    assert result["physically_validated"] is result["sensor_contact_time_known"] is False
    assert "samples_xy_px" not in result and "impact" not in result
    assert call("continuous-metric-history").json["shots"] == []


@pytest.mark.parametrize(("field", "value", "message"), [
    ("stationary_confirmed", False, "stationary"),
    ("first_index", 1, "consecutive"),
    ("frame_sha256", ["b" * 64, "c" * 64], "hashes"),
    ("mode", {"width": 4, "height": 4}, "original recording mode"),
])
def test_review_does_not_substitute_frame_identities(local_review, field, value, message):  # noqa: F811
    call, request = _address_recording(local_review)
    response = call("continuous-optical-edge-review", {**request, field: value})
    assert response.status_code == 422 and message in response.json["error"]


def test_native_uv_changes_do_not_make_repeated_luma_a_new_observation(local_review):  # noqa: F811
    call, request = _address_recording(local_review, repeat_luma=True)
    assert len(set(request["frame_sha256"])) == 2
    response = call("continuous-optical-edge-review", request)
    assert response.status_code == 422
    assert "identical native luminance crops" in response.json["error"].lower()


def test_changing_only_ball_core_cannot_corroborate_stationary_edge(local_review):  # noqa: F811
    call, request = _address_recording(local_review, core_only=True)
    assert len(set(request["frame_sha256"])) == 2
    response = call("continuous-optical-edge-review", request)
    assert response.status_code == 422
    assert "sampled edge bands" in response.json["error"].lower()
