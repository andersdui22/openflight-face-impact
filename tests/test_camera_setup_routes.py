import io
import json
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
from zipfile import ZipFile

from openflight import server
from openflight.camera.offline_capture_recording import load_offline_capture

HEADERS = {"X-OpenFlight-Camera-Setup": "1"}
BASE = "/api/face-impact/camera-setup/"


def test_fixture_reconnect_and_diagnostic_archive(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    monkeypatch.setattr("openflight.camera.camera_setup_routes._producer_sha", lambda: "a" * 40)
    client = server.app.test_client()
    settings = {"identity": "fixture:camera-setup-v1", "width": 320, "height": 200, "fps": 60,
                "exposure": -6, "gain": 10, "pre_frames": 4, "post_frames": 5}
    assert client.post(BASE + "start", json=settings, headers=HEADERS).status_code == 200
    first = server.windows_usb_runtime
    try:
        denied = client.post(BASE + "start", json={**settings, "identity": "index:0"}, headers=HEADERS)
        assert denied.status_code == 422
        assert server.windows_usb_runtime is first
        assert client.post(BASE + "start", json=settings, headers=HEADERS).status_code == 200
        assert not first.is_running
        deadline = monotonic() + 2
        while server.windows_usb_runtime.frames_received < 6 and monotonic() < deadline:
            sleep(.01)
        status = client.get("/api/camera/usb/status").json
        assert status["requested"]["requested_fps"] == 60
        assert status["delivered_size"] == [320, 200]
        assert status["driver_controls"]["exposure"]["reported"] == -6
        export = client.post(BASE + "record", json={"purpose": "checkerboard"}, headers=HEADERS)
        assert export.status_code == 200, export.json
        with ZipFile(io.BytesIO(export.data)) as package:
            meta = json.loads(package.read("diagnostic.json"))
            path = Path(tmp_path) / "capture.zip"
            path.write_bytes(package.read("capture.zip"))
        capture = load_offline_capture(path).capture
        assert (capture.pre_trigger_count, capture.post_trigger_count) == (4, 5)
        assert meta["capture_zip_sha256"] == sha256(path.read_bytes()).hexdigest()
        assert meta["purpose"] == "checkerboard"
        assert meta["identity"]["opened"] == "fixture:camera-setup-v1"
        assert meta["identity"]["status"] == "fixture_match"
        assert len(meta["host_intervals_ns"]) == 8
        assert all(interval > 0 for interval in meta["host_intervals_ns"])
        assert all(frame.sensor_timestamp_is_host_alias for frame in capture.frames)
        assert meta["session_id"] == capture.session_id and meta["shot_id"] == capture.shot_id
        assert meta["sensor_exposure_timestamp"] is None
        assert meta["physically_validated"] is False
    finally:
        assert client.post(BASE + "stop", json={}, headers=HEADERS).status_code == 200


def test_pnp_inventory_preserves_identity_without_capture_index(monkeypatch):
    from types import SimpleNamespace

    from openflight.camera import windows_camera_inventory as inventory

    rows = [
        {"FriendlyName": "USB Camera", "InstanceId": "USB\\VID_A\\PORT_1", "Status": "OK"},
        {"FriendlyName": "USB Camera", "InstanceId": "USB\\VID_A\\PORT_2", "Status": "OK"},
        {"FriendlyName": "USB Camera", "InstanceId": "usb\\vid_a\\port_2", "Status": "OK"},
    ]
    monkeypatch.setattr(inventory.sys, "platform", "win32")
    monkeypatch.setattr(inventory.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(inventory.subprocess, "run", lambda *_a, **_kw: SimpleNamespace(stdout=json.dumps(rows)))
    result = inventory.windows_camera_inventory()
    assert {item["identity"].casefold() for item in result} == {"usb\\vid_a\\port_1", "usb\\vid_a\\port_2"}
    assert all(item["capture_identity_verified"] is False and "index" not in item for item in result)


def test_recording_window_changes_without_reopening_or_exceeding_capacity(monkeypatch):
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    monkeypatch.setattr("openflight.camera.camera_setup_routes._producer_sha", lambda: "a" * 40)
    client = server.app.test_client()
    settings = {"identity": "fixture:camera-setup-v1", "width": 320, "height": 200, "fps": 120,
                "pre_frames": 10000, "post_frames": 10000}
    assert client.post(BASE + "start", json=settings, headers=HEADERS).status_code == 200
    owner = server.windows_usb_runtime
    try:
        too_large = client.post(BASE + "record", json={"pre_frames": 512, "post_frames": 512}, headers=HEADERS)
        assert too_large.status_code == 422
        assert "512 total" in too_large.json["error"]
        deadline = monotonic() + 2
        while owner.ring.buffered_frames < 24 and monotonic() < deadline:
            sleep(.01)
        export = client.post(BASE + "record", json={"pre_ms": 200, "post_ms": 200}, headers=HEADERS)
        assert export.status_code == 200
        assert export.headers["X-OpenFlight-Exported-Frames"] == "48"
        with ZipFile(io.BytesIO(export.data)) as package:
            meta = json.loads(package.read("diagnostic.json"))
            assert meta["recording_window"] == {"pre_frames": 24, "post_frames": 24, "requested_ms": [200, 200]}
        assert owner is server.windows_usb_runtime
        assert owner.is_running
    finally:
        assert client.post(BASE + "stop", json={}, headers=HEADERS).status_code == 200


def test_saved_physical_camera_reconnects_only_to_exact_identity(monkeypatch):
    from types import SimpleNamespace

    import numpy as np

    from openflight.camera import camera_setup_routes, windows_media_foundation
    from openflight.camera.windows_usb import WindowsUsbCamera

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    monkeypatch.setattr(camera_setup_routes, "_managed", None)
    monkeypatch.setattr(camera_setup_routes, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-token")
    real_start = WindowsUsbCamera.start_reconnecting

    def fast_start(camera):
        real_start(camera, interval_s=.02)

    monkeypatch.setattr(WindowsUsbCamera, "start_reconnecting", fast_start)
    opens, handles = [], []

    class TestNativeDevice:
        capture_backend = "media_foundation"

        def __init__(self, identity, mode, _exposure_mode, **_kwargs):
            opens.append((identity, mode.settings()))
            if len(opens) == 1:
                raise RuntimeError("device not connected yet")
            assert not handles or handles[-1].released
            self.opened_identity = "another-camera" if len(opens) == 2 else identity
            self.mode = mode
            self.released = False
            self.reads = 0
            handles.append(self)

        def isOpened(self):
            return True

        def set(self, _prop, _value):
            return True

        def get(self, prop):
            return {3: self.mode.width, 4: self.mode.height, 5: 120}[prop]

        def read(self):
            self.reads += 1
            sleep(.002)
            if self is handles[1] and self.reads > 4:
                return False, None
            return True, np.full((2, 4), 80, np.uint8)

        def release(self):
            self.released = True

    monkeypatch.setattr(windows_media_foundation, "MediaFoundationCamera", TestNativeDevice)
    client = server.app.test_client()
    request = {
        "identity": "saved-exact-link",
        "mode": {"width": 4, "height": 2, "numerator": 120, "denominator": 1, "format": 2},
        "activate_physical": True,
    }
    installed = {**HEADERS, "X-OpenFlight-Physical-Camera": "test-token"}
    assert client.post(BASE + "restore-selected", json=request, headers=HEADERS).status_code == 403
    assert server.windows_usb_runtime is None
    assert not opens
    assert client.post(BASE + "restore-selected", json=request, headers=installed).json["auto_reconnect"]
    owner = server.windows_usb_runtime
    try:
        # Reopening the dashboard cannot stop or replace a runtime already in use.
        response = client.post(BASE + "restore-selected", json=request, headers=installed)
        assert response.json["already_owned"] and server.windows_usb_runtime is owner
        deadline = monotonic() + 2
        while (len(handles) < 3 or owner.frames_received < 6) and monotonic() < deadline:
            sleep(.01)
        assert len(opens) == 4 and len(handles) == 3
        assert handles[0].reads == 0  # identity mismatch never feeds the preview
        assert handles[1].released
        assert all(identity == request["identity"] and row["format"] == 2 for identity, row in opens)
        assert owner.reconnect_enabled and owner.identity_diagnostics["status"] == "handle_match"
        assert owner.ring.latest_frame.image.tobytes() == b"P" * 8
    finally:
        assert client.post(BASE + "stop", json={}, headers=installed).status_code == 200
    assert handles[-1].released and not owner.reconnect_enabled


def test_club_preview_reuses_the_existing_camera_and_rejects_stale_binding(monkeypatch):
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    client = server.app.test_client()
    identity = "fixture:camera-setup-v1"
    settings = {"identity": identity, "width": 320, "height": 200, "fps": 60}
    assert client.post(BASE + "start", json=settings, headers=HEADERS).status_code == 200
    owner = server.windows_usb_runtime
    try:
        deadline = monotonic() + 2
        while not owner.ring.recent_setup_frames() and monotonic() < deadline:
            sleep(.01)
        assert client.post(BASE + "live-club-preview", json={"identity": "stale"}, headers=HEADERS).status_code == 409
        assert client.post(BASE + "live-club-preview", json={"identity": identity, "mode": {}},
                           headers=HEADERS).status_code == 409
        response = client.post(BASE + "live-club-preview", json={"identity": identity, "mode": None}, headers=HEADERS)
        assert response.status_code == 200, response.json
        assert response.headers["Cache-Control"] == "no-store"
        assert (response.json["width"], response.json["height"], response.json["count"]) == (320, 200, 0)
        assert owner is server.windows_usb_runtime and owner.is_running
        assert not owner.ring.capture_busy and owner.ring.pop_capture() is None
    finally:
        assert client.post(BASE + "stop", json={}, headers=HEADERS).status_code == 200


def test_desktop_diagnostic_keeps_twenty_each_side_and_one_explicit_anchor(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    monkeypatch.setattr("openflight.camera.camera_setup_routes._producer_sha", lambda: "a" * 40)
    client = server.app.test_client()
    settings = {"identity": "fixture:camera-setup-v1", "width": 320, "height": 200, "fps": 120}
    assert client.post(BASE + "start", json=settings, headers=HEADERS).status_code == 200
    try:
        deadline = monotonic() + 2
        owner = server.windows_usb_runtime
        while owner.ring.buffered_frames < 20 and monotonic() < deadline:
            sleep(.01)
        response = client.post(BASE + "record", json={"pre_frames": 20, "post_frames": 20,
                               "include_trigger_frame": True}, headers=HEADERS)
        assert response.status_code == 200, response.json
        assert response.headers["X-OpenFlight-Exported-Frames"] == "41"
        with ZipFile(io.BytesIO(response.data)) as package:
            diagnostic = json.loads(package.read("diagnostic.json"))
            inner = Path(tmp_path) / "diagnostic.zip"
            inner.write_bytes(package.read("capture.zip"))
        assert diagnostic["trigger_frame"] == {"index": 20, "source": "first_delivery_after_application_trigger"}
        assert diagnostic["sensor_exposure_timestamp"] is None
        assert diagnostic["recording_window"] == {"pre_frames": 20, "post_frames": 20, "requested_ms": None}
        frames = load_offline_capture(inner).capture.frames
        assert len(frames[:20]) == 20 and len(frames[21:]) == 20
        assert frames[19].host_timestamp_ns < frames[20].host_timestamp_ns < frames[21].host_timestamp_ns
    finally:
        assert client.post(BASE + "stop", json={}, headers=HEADERS).status_code == 200
