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


def test_optics_rescue_upload_uses_live_handle_and_never_uses_uploaded_identity(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-token")
    identity = {"opened": "native-elp", "selected": "native-elp", "backend": "media_foundation",
                "status": "handle_match"}
    mode = {"width": 640, "height": 480, "numerator": 210, "denominator": 1,
            "pixel_format": "NV12", "format": 2}
    camera = SimpleNamespace(is_running=True, delivery_stale=False, delivered_size=(640, 480),
                             identity_diagnostics=identity, reported_native_mode=mode)
    monkeypatch.setattr(server, "windows_usb_runtime", camera)
    calls = []

    def reviewed(source, **options):
        calls.append((source.read(), options))
        return {"optics_status": "original_fit_reproduced", "optics_candidate_json": "{}",
                "physically_validated": False, "metric_impact_ready": False, "archived": False}

    monkeypatch.setattr("openflight.camera.calibration_rescue_route.preview_rescue_zip", reviewed)
    client = server.app.test_client()
    headers = {**HEADERS, "X-OpenFlight-Physical-Camera": "test-token"}

    def send(*, with_headers=headers, **selection):
        return client.post(BASE + "calibration-rescue-preview", headers=with_headers,
                           data={"backup": (io.BytesIO(b"local original archive"), "backup.zip"), **selection})

    assert send(with_headers=HEADERS).status_code == 403
    assert send(selection='{"profile":2,"club_id":"demo","active_identity":"untrusted"}').status_code == 422
    response = send(selection='{"profile":2,"club_id":"demo"}')
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert response.json["archived"] is False
    assert calls == [(b"local original archive", {"active_identity": "native-elp", "active_mode": mode,
                                                 "selection": {"profile": 2, "club_id": "demo"}})]
    camera.delivery_stale = True
    assert send().status_code == 409
    camera.delivery_stale = False
    camera.identity_diagnostics = {**identity, "backend": "fixture"}
    assert send().status_code == 409
    assert server.windows_usb_runtime is camera
    assert len(calls) == 1
    assert list(tmp_path.iterdir()) == []


def test_optics_rescue_upload_withholds_if_the_camera_changes_during_review(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-token")
    mode = {"width": 640, "height": 480, "format": 2}
    identity = {"opened": "native-elp", "selected": "native-elp", "backend": "media_foundation",
                "status": "handle_match"}
    camera = SimpleNamespace(is_running=True, delivery_stale=False, delivered_size=(640, 480),
                             identity_diagnostics=identity, reported_native_mode=mode)
    monkeypatch.setattr(server, "windows_usb_runtime", camera)

    def camera_switched(*_args, **_kwargs):
        server.windows_usb_runtime = SimpleNamespace(**vars(camera))
        return {"optics_candidate_json": "{}"}

    monkeypatch.setattr("openflight.camera.calibration_rescue_route.preview_rescue_zip", camera_switched)
    client = server.app.test_client()
    response = client.post(BASE + "calibration-rescue-preview",
                           headers={**HEADERS, "X-OpenFlight-Physical-Camera": "test-token"},
                           data={"backup": (io.BytesIO(b"local original archive"), "backup.zip")})
    assert response.status_code == 409
    assert "optics_candidate_json" not in response.json


def test_optics_rescue_upload_rejects_malformed_zip_without_disclosing_data(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-token")
    monkeypatch.setattr(server, "windows_usb_runtime", SimpleNamespace(
        is_running=True, delivery_stale=False, delivered_size=(640, 480),
        identity_diagnostics={"opened": "native-elp", "selected": "native-elp",
                              "backend": "media_foundation", "status": "handle_match"},
        reported_native_mode={"width": 640, "height": 480, "format": 2},
    ))
    response = server.app.test_client().post(
        BASE + "calibration-rescue-preview", headers={**HEADERS, "X-OpenFlight-Physical-Camera": "test-token"},
        data={"backup": (io.BytesIO(b"unrelated private file bytes"), "backup.zip")},
    )
    assert response.status_code == 422 and response.headers["Cache-Control"] == "no-store"
    assert b"unrelated" not in response.data


def test_club_marker_pattern_checks_known_axes_and_single_dot_losses_without_camera(monkeypatch):
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    client = server.app.test_client()
    request = {"club": "Synthetic", "width": 640, "height": 480}
    patterns = [
        ([[100, 100], [150, 100], [150, 140], [100, 140]], "ambiguous"),
        ([[100, 100], [167, 107], [146, 150], [107, 130]], "matched_full"),
        ([[100, 100], [167, 107], [146, 150], [107, 130], [125, 103]], "matched_full"),
    ]
    for points, expected in patterns:
        response = client.post(BASE + "club-marker-pattern-review", headers=HEADERS,
                               json={**request, "reference_px": points})
        assert response.status_code == 200, response.json
        assert response.json["full"] == expected
        assert response.json["physically_validated"] is False
        assert [row["missing_slot"] for row in response.json["single_omissions"]] == list(range(1, len(points) + 1))
        if expected == "matched_full":
            assert all(row["status"] == "matched_partial" for row in response.json["single_omissions"])
        assert server.windows_usb_runtime is None
    invalid = client.post(BASE + "club-marker-pattern-review", headers=HEADERS,
                          json={**request, "reference_px": [[-1, 0]] * 4})
    assert invalid.status_code == 422
