"""Preferred camera startup selection, opt-in and single ownership without hardware."""

from time import monotonic, sleep
from types import SimpleNamespace

import numpy as np

from openflight import server
from openflight.camera import camera_setup_routes, windows_media_foundation as mf

ELP = {"identity": r"\\?\usb#vid_32e4&pid_9281&mi_00#development", "name": "Global Shutter Camera"}
OTHER = {"identity": r"\\?\usb#vid_32e4&pid_92810#other", "name": "Global Shutter Camera"}
MODE = {"width": 640, "height": 480, "numerator": 10_000_000, "denominator": 47_619,
        "format": 2, "pixel_format": "NV12"}
HEADERS = {"X-OpenFlight-Camera-Setup": "1"}
DESKTOP = {**HEADERS, "X-OpenFlight-Physical-Camera": "preferred-test"}
BASE = "/api/face-impact/camera-setup/"


def test_preferred_selection_uses_hardware_id_and_exact_mode():
    def modes(identity):
        assert identity == ELP["identity"]
        return [
            {**MODE, "numerator": 120, "denominator": 1},
            {**MODE, "format": 3, "pixel_format": "MJPG"},
            MODE,
            MODE.copy(),
        ]

    assert mf.preferred_elp_capture([OTHER, ELP], modes) == {"state": "preferred", "device": ELP, "mode": MODE}
    assert mf.preferred_elp_capture([OTHER], modes) == {"state": "not-found"}
    second = {**ELP, "identity": ELP["identity"] + "-two"}
    assert mf.preferred_elp_capture([ELP, second], modes) == {"state": "ambiguous-device"}
    assert mf.preferred_elp_capture([ELP], lambda _: [{**MODE, "width": 320}]) == {"state": "no-preferred-mode"}
    assert mf.preferred_elp_capture([ELP], lambda _: [
        MODE, {**MODE, "numerator": 210, "denominator": 1},
    ]) == {"state": "ambiguous-mode"}


def test_preferred_route_uses_the_same_reconnecting_camera_owner(monkeypatch):
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    monkeypatch.setattr(server, "camera_capture_runtime", None)
    monkeypatch.setattr(server, "shutdown_cleanup_started", False)
    monkeypatch.setattr(camera_setup_routes, "_managed", None)
    monkeypatch.setattr(camera_setup_routes, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "preferred-test")
    scans, opens, controls, presets = [], [], [], []

    def scan():
        scans.append(1)
        return [ELP]

    class FakeCamera:
        def __init__(self, identity, mode, exposure_mode, **_kwargs):
            self.opened_identity = identity
            self.controls = {}
            opens.append((identity, mode.settings(), exposure_mode))

        def validate_manual_profile(self, exposure, gain):
            assert (exposure, gain) == (-6, 100)

        def apply_elp_ir_picture_settings(self):
            presets.append(self.opened_identity)

        def isOpened(self):
            return True

        def set(self, code, value):
            self.controls[code] = value
            controls.append((code, value))
            return True

        def get(self, code):
            return self.controls[code]

        def read(self):
            sleep(.005)
            return True, np.full((480, 640), 80, np.uint8)

        def release(self):
            pass

    monkeypatch.setattr(mf, "scan_devices", scan)
    monkeypatch.setattr(mf, "announced_modes", lambda _: [MODE])
    monkeypatch.setattr(mf, "MediaFoundationCamera", FakeCamera)
    client = server.app.test_client()
    assert client.post(BASE + "restore-preferred-elp", json={}, headers=HEADERS).status_code == 403
    assert not scans and not opens
    response = client.post(BASE + "restore-preferred-elp", json={}, headers=DESKTOP)
    assert response.status_code == 200 and response.json["state"] == "preferred"
    assert response.json["device"] == ELP and response.json["mode"] == MODE
    owner = server.windows_usb_runtime
    try:
        deadline = monotonic() + 2
        while owner.frames_received == 0 and monotonic() < deadline:
            sleep(.01)
        assert owner.frames_received > 0
        assert owner.reconnect_enabled
        assert opens == [(ELP["identity"], MODE, "manual")]
        assert (14, 100) in controls and (15, -6) in controls
        assert presets == [ELP["identity"]]
        repeat = client.post(BASE + "restore-preferred-elp", json={}, headers=DESKTOP)
        assert repeat.json == {"state": "already-owned"}
        assert server.windows_usb_runtime is owner and len(scans) == 1
    finally:
        assert client.post(BASE + "stop", json={}, headers=DESKTOP).status_code == 200
