"""Lossless import of native replay exports without a camera or trusted measurement claim."""

import io
import json
from hashlib import sha256
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from openflight.camera import continuous_recording_routes as routes
from openflight.camera.continuous_recording import open_recording, read_payload
from openflight.camera.continuous_recording_import import (
    IMPORTED_RECORDING_SOURCE,
    import_original_recording,
)

MODE = {"width": 4, "height": 2, "format": 2, "pixel_format": "NV12", "numerator": 210, "denominator": 1}


def original_zip(*, first=40, corrupt=False, extra=False, mismatched_mode=False, duplicate=False,
                 count=3, captured_confirmation=None):
    frames, payloads = [], []
    for index in range(first, first + count):
        data = bytes([index]) * 12
        payloads.append(data)
        frames.append({
            "index": index,
            "size": len(data),
            "offset": index * 12,
            "host_timestamp_ns": 10_000_000 + index,
            "driver_sample": {"delivery_sequence": index + 10, "sample_time_100ns": 500 + index},
            "sha256": sha256(data).hexdigest(),
            "file": f"frames/{index:05}.bin",
        })
    mode = {**MODE, "format": 1} if mismatched_mode else MODE
    manifest = {
        "schema": "openflight-continuous-v1", "id": "a" * 32, "app_sha": "b" * 40,
        "source": "native_camera_diagnostic", "mode": mode, "requested_fps": 210,
        "interval": [first, first + count - 1], "frames": frames, "physically_validated": True,
        "state": "partial", "automatic_shot": {"replay_departure_bracket_indexes": [first + 1, first + 2]},
    }
    if captured_confirmation is not None:
        manifest["automatic_shot"].update(
            replay_confirmation_frame_index=captured_confirmation,
            detection_settings={"threshold": 140, "minimum_area": 130, "marker_threshold": 210},
        )
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("recording.json", json.dumps(manifest))
        for row, data in zip(frames, payloads, strict=True):
            archive.writestr(row["file"], bytes(12) if corrupt else data)
        if extra:
            archive.writestr("../foreign.bin", b"unrelated")
        if duplicate:
            with pytest.warns(UserWarning, match="Duplicate name"):
                archive.writestr(frames[0]["file"], payloads[0])
    return output.getvalue(), payloads


def test_imports_original_subset_without_overwriting_exported_indexes_or_measurements(tmp_path):
    payload, originals = original_zip()
    imported = import_original_recording(tmp_path, io.BytesIO(payload), len(payload))
    assert imported["archive_sha256"] == sha256(payload).hexdigest()
    assert imported["recording_id"] != "a" * 32
    assert imported["frames"] == 3
    target = tmp_path / imported["recording_id"]
    manifest = open_recording(target)
    assert manifest["mode"] == MODE
    assert manifest["source"] == IMPORTED_RECORDING_SOURCE
    assert manifest["physically_validated"] is False
    assert manifest["import_provenance"]["original_recording_state"] == "partial"
    assert manifest["automatic_shot"]["replay_departure_bracket_indexes"] == [1, 2]
    with (target / "frames.bin").open("rb") as stream:
        for index, row in enumerate(manifest["frames"]):
            assert row["index"] == index
            assert row["original_export_frame_index"] == 40 + index
            assert row["host_timestamp_ns"] == 10_000_040 + index
            assert row["driver_sample"]["delivery_sequence"] == 50 + index
            assert read_payload(stream, row) == originals[index]


@pytest.mark.parametrize(("option", "reason"), [
    ("corrupt", "SHA-256"), ("duplicate", "duplicate"), ("extra", "not listed"), ("mismatched_mode", "do not match"),
])
def test_bad_import_does_not_publish_partial_frames(tmp_path, option, reason):
    payload, _ = original_zip(**{option: True})
    with pytest.raises(ValueError, match=reason):
        import_original_recording(tmp_path, io.BytesIO(payload), len(payload))
    assert not list(tmp_path.glob("*/recording.json"))


def test_invalid_or_short_upload_has_no_visible_recording(tmp_path):
    payload, _ = original_zip()
    with pytest.raises(ValueError, match="declared length"):
        import_original_recording(tmp_path, io.BytesIO(payload[:-1]), len(payload))
    with pytest.raises(ValueError, match="archive or CRC"):
        import_original_recording(tmp_path, io.BytesIO(b"non-ZIP"), 7)
    assert not list(tmp_path.glob("*/recording.json"))


def test_authorized_import_is_replay_capable_but_not_live_calibration(tmp_path, monkeypatch):
    from openflight import server

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", tmp_path / "session.sqlite3")
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-camera-capability")
    monkeypatch.setattr(routes, "_producer_sha", lambda: "d" * 40)
    monkeypatch.setattr(routes, "_job", None)
    monkeypatch.setattr(routes, "_live", None)
    client = server.app.test_client()
    base = "/api/face-impact/camera-setup/"
    headers = {"X-OpenFlight-Camera-Setup": "1"}
    payload, _ = original_zip()
    def upload(authorization):
        return client.post(base + "continuous-original-import", data=payload, content_type="application/zip",
                           headers=authorization)
    assert upload(headers).status_code == 403
    headers["X-OpenFlight-Physical-Camera"] = "test-camera-capability"
    response = upload(headers)
    assert response.status_code == 201, response.json
    rec = response.json["recording_id"]
    assert client.post(base + "continuous-open", json={"id": rec},
                       headers={"X-OpenFlight-Camera-Setup": "1"}).status_code == 403
    result = client.post(base + "continuous-open", json={"id": rec}, headers=headers)
    assert result.json["source"] == IMPORTED_RECORDING_SOURCE
    preview = client.post(base + "continuous-frame", json={"id": rec, "index": 1}, headers=headers)
    assert preview.data.startswith(b"\x89PNG")
    blocked = client.post(base + "continuous-calibrate", json={"id": rec}, headers=headers)
    assert blocked.status_code == 422 and "not the live calibration" in blocked.json["error"]


@pytest.mark.parametrize(("confirmation", "count", "expected"), (
    (43, 4, 3),
    (43, 3, None),
    (44, 5, None),
    (True, 4, None),
    (43.0, 4, None),
))
def test_import_only_keeps_an_original_confirmation_in_the_exported_window(
    tmp_path, confirmation, count, expected,
):
    payload, originals = original_zip(count=count, captured_confirmation=confirmation)
    imported = import_original_recording(tmp_path, io.BytesIO(payload), len(payload))
    target = tmp_path / imported["recording_id"]
    manifest = open_recording(target)
    assert manifest["source"] == IMPORTED_RECORDING_SOURCE
    assert manifest["physically_validated"] is False
    event = manifest["automatic_shot"]
    assert event["replay_departure_bracket_indexes"] == [1, 2]
    assert event.get("replay_confirmation_frame_index") == expected
    assert event["detection_settings"]["threshold"] == 140
    assert (target / "frames.bin").read_bytes() == b"".join(originals)
