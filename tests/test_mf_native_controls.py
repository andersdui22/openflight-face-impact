"""Live camera driver controls, using an invented capability set."""
import threading

import numpy as np
import pytest

from openflight.camera import windows_media_foundation as mf
from openflight.camera.windows_usb import UsbCameraSettings, WindowsUsbCamera


class Driver:
    def __init__(self):
        self.current = {15: (-4, 2), 100: (4, 2), 107: (200, 1)}
        self.writes = []

    def ofi_control(self, handle, prop, setting, value, flags):
        if prop not in self.current:
            return -1
        if setting:
            self.writes.append((prop, value._obj.value, flags._obj.value))
            if prop == 100 and value._obj.value == 10:
                return -1
            self.current[prop] = (value._obj.value, flags._obj.value)
        else:
            value._obj.value, flags._obj.value = self.current[prop]
        return 0

    def ofi_control_range(self, handle, prop, *outputs):
        ranges = {15: (-8, -2, 1, -6, 3), 100: (0, 10, 2, 6, 2), 107: (100, 500, 100, 200, 1)}
        if prop not in ranges:
            return -1
        for output, value in zip(outputs, ranges[prop]):
            output._obj.value = value
        return 0


@pytest.fixture
def native():
    camera = mf.MediaFoundationCamera.__new__(mf.MediaFoundationCamera)
    camera._dll = Driver()
    camera._handle = None
    camera._exposure_mode = "unchanged"
    camera._auto_accepted = None
    return camera


def test_inventory_omits_unsupported_and_reports_auto_only(native):
    rows = native.change_controls({})["controls"]
    assert set(rows) == {"exposure", "brightness", "white_balance"}
    assert rows["brightness"]["default"] == 6 and rows["brightness"]["step"] == 2
    assert rows["white_balance"]["reported_mode"] == "auto"
    assert not rows["white_balance"]["supports_manual"]
    assert not native._dll.writes


def test_default_and_auto_readback_and_rejection(native):
    first = native.change_controls({"changes": {"exposure": {"mode": "auto"},
                                                "brightness": {"mode": "manual", "value": 10}}})
    assert first["controls"]["exposure"]["reported_mode"] == "auto"
    assert not first["results"]["brightness"]["accepted_by_driver"]
    assert first["controls"]["brightness"]["reported"] == 4
    reset = native.change_controls({"changes": {"brightness": {"mode": "default"}}})
    assert reset["controls"]["brightness"]["reported"] == 6
    all_reset = native.change_controls({"restore_all": True})
    assert all_reset["controls"]["exposure"]["reported"] == -6
    assert all_reset["controls"]["exposure"]["reported_mode"] == "manual"
    assert set(all_reset["results"]) == {"exposure", "brightness"}


@pytest.mark.parametrize("bad_control", [
    {"brightness": {"mode": "manual", "value": 3}},
    {"brightness": {"mode": "manual", "value": True}},
    {"unknown": {"mode": "default"}},
    {"white_balance": {"mode": "default"}},
])
def test_bad_batch_is_not_partially_applied(native, bad_control):
    with pytest.raises(ValueError):
        native.change_controls({"changes": {"exposure": {"mode": "default"}, **bad_control}})
    assert not native._dll.writes


def test_control_is_serviced_on_reader_and_frame_bytes_are_unmodified():
    class Reader:
        def isOpened(self):
            return True

        def get(self, prop):
            return self.settings[prop]

        def set(self, prop, value):
            self.settings[prop] = value

        def read(self):
            self.thread_id = threading.get_ident()
            threading.Event().wait(0.002)
            return True, np.full((2, 4), 71, np.uint8)

        def change_controls(self, data):
            assert threading.get_ident() == self.thread_id
            return {"controls": {}, "results": {}}

        def exposure_diagnostics(self):
            return {}

        def release(self):
            pass

    reader = Reader()
    reader.settings = {}
    camera = WindowsUsbCamera(UsbCameraSettings(width=4, height=2), camera_factory=lambda _: reader)
    camera.start()
    try:
        assert camera.change_native_controls({}) == {"controls": {}, "results": {}}
        assert camera.ring.latest_frame.image.tobytes() == b"G" * 8
    finally:
        camera.stop()
