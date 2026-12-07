"""Stationary native-reference workflow with simulated sample receipts."""
import hashlib
import json
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest

from openflight.camera.static_reference_capture import StaticReferenceSession, inspect_board
from openflight.camera.windows_media_foundation import validated_mode

ELP = r"\\?\usb#vid_32e4&pid_9281#test"
CEILING = r"\\?\usb#vid_abcd&pid_0001#test"


def mode(width, height, numerator):
    return validated_mode(dict(width=width, height=height, numerator=numerator, denominator=1, format=2)).settings()


CAMERAS = {"elp": {"identity": ELP, "mode": mode(640, 480, 210)},
           "overhead": {"identity": CEILING, "mode": mode(1920, 1080, 30)}}


def image(width, height, good=True):
    raster = np.full((height, width), 120, dtype=np.uint8)
    if good:
        s = 28
        for y in range(7):
            for x in range(10):
                raster[60+y*s:60+(y+1)*s, 60+x*s:60+(x+1)*s] = 15 if (x+y)%2 else 240
    return raster


def sample(camera, good=True):
    mode_data = camera["mode"]
    w, h = mode_data["width"], mode_data["height"]
    raw = image(w, h, good).tobytes() + bytes([128]) * (w * h // 2)
    return raw, {**camera, "sample": {"python_received_sha256": hashlib.sha256(raw).hexdigest(),
                                      "discontinuity": False}, "captured_utc_ns": 200}


@pytest.fixture
def session():
    state = StaticReferenceSession()
    yield state
    state.close()


def test_native_pair_red_single_retake_keep_passed_frame_and_export(session):
    recorded = {side: sample(camera, good=side == "elp") for side, camera in CAMERAS.items()}
    row = session.capture({"cameras": CAMERAS, "stationary_confirmed": True},
                          lambda camera: recorded["elp" if camera["identity"] == ELP else "overhead"])
    assert row["reference_id"] == "REF-001"
    assert row["frames"]["elp"]["ok"]
    assert row["frames"]["overhead"]["ok"] is False
    assert row["attempts"][0]["method"] == "parallel_independent_handles"
    before = row["frames"]["elp"]["sha256"]
    retake = session.capture({"cameras": CAMERAS, "stationary_confirmed": True,
                              "reference_id": "REF-001", "role": "overhead"}, sample)
    assert retake["frames"]["elp"]["sha256"] == before
    assert retake["frames"]["overhead"]["ok"]
    assert len(retake["frames"]["overhead"]["corners_px"]) == 54
    with session.export() as output, ZipFile(BytesIO(output.read())) as archive:
        assert archive.testzip() is None
        index = json.loads(archive.read("references.json"))
        assert not index["exposure_sync_verified"]
        assert not index["physical_calibration_verified"]
        assert not index["axes_and_orientation_match_verified"]
        assert index["reference_values"]["ball_diameter_mm"] == 42.67
        for role, frame in index["references"][0]["frames"].items():
            assert archive.read(frame["file"]) == sample(CAMERAS[role])[0]
            assert "preview" not in frame


def test_parallel_open_failure_falls_back_to_two_ordered_reads(session):
    calls = []

    def intermittent(camera):
        calls.append(camera["identity"])
        if len(calls) <= 2:
            raise OSError("Driver refused simultaneous opening")
        return sample(camera)

    row = session.capture({"cameras": CAMERAS, "stationary_confirmed": True}, intermittent)
    assert calls[-2:] == [ELP, CEILING]
    assert row["attempts"][0]["method"] == "sequential"
    assert all(frame["ok"] for frame in row["frames"].values())


def test_preview_does_not_store_and_normal_capture_needs_stationarity(session):
    row = session.capture({"cameras": CAMERAS, "preview": True, "strategy": "sequential"}, sample)
    assert row["capture_method"] == "sequential"
    assert not session.pairs
    with pytest.raises(ValueError, match="still"):
        session.capture({"cameras": CAMERAS}, sample)


def test_native_identity_receipt_must_match(session):
    def wrong_camera(camera):
        raw, meta = sample(camera)
        return raw, {**meta, "identity": "different"}
    row = session.capture({"cameras": CAMERAS, "stationary_confirmed": True}, wrong_camera)
    assert not any(frame["ok"] for frame in row["frames"].values())
    assert all("file" not in frame for frame in row["frames"].values())


def test_no_green_status_without_all_checkerboard_corners():
    assert not inspect_board(image(640, 480, False))["ok"]


def test_http_capture_is_separate_from_primary_runtime(monkeypatch, session):
    from types import SimpleNamespace

    from openflight import server
    from openflight.camera import camera_setup_routes

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "camera_capture_runtime", None)
    monkeypatch.setattr(server, "shutdown_cleanup_started", False)
    active_owner = object()
    monkeypatch.setattr(server, "windows_usb_runtime", active_owner)
    monkeypatch.setattr(camera_setup_routes, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-token")
    monkeypatch.setitem(server.app.extensions, "openflight_static_reference_session", session)
    monkeypatch.setattr(session, "capture", lambda data: StaticReferenceSession.capture(session, data, sample))

    pair_url = "/api/face-impact/camera-setup/static-reference-capture"
    request = {"cameras": CAMERAS, "stationary_confirmed": True,
               "site": {"elp_height_from_floor_mm": 2500, "elp_horizontal_distance_to_mat_center_mm": 2200}}
    headers = {"X-OpenFlight-Camera-Setup": "1"}
    with server.app.test_client() as client:
        assert client.post(pair_url, json=request, headers=headers).status_code == 403
        headers["X-OpenFlight-Physical-Camera"] = "test-token"
        assert client.post(pair_url, json=request, headers=headers).status_code == 409
        assert server.windows_usb_runtime is active_owner
        monkeypatch.setattr(server, "windows_usb_runtime", None)
        response = client.post(pair_url, json=request, headers=headers)
        assert response.status_code == 200 and response.json["reference_id"] == "REF-001"
        export = client.post("/api/face-impact/camera-setup/static-reference-export", json={}, headers=headers)
        assert export.status_code == 200 and export.mimetype == "application/zip"
        with ZipFile(BytesIO(export.data)) as archive:
            document = json.loads(archive.read("references.json"))
            assert document["reference_values"]["elp_height_from_floor_mm"] == 2500
