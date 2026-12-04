"""Hardware-free checks for ELP controls outside the basic COM enum range."""

from types import SimpleNamespace

import pytest

from openflight.camera import windows_media_foundation as mf


class _Driver:
    def __init__(self):
        self.ranges = {15: (-12, -2, 1, -6, 3), 109: (0, 3, 1, 2, 3), 207: (0, 1, 1, 1, 2)}
        self.current = {15: (-5, 2), 109: (1, 2), 207: (0, 2)}
        self.requests = []
        self.ignored = set()

    def ofi_control(self, _handle, prop, setting, value, flags):
        if prop not in self.current:
            return -1
        if not setting:
            value._obj.value, flags._obj.value = self.current[prop]
            return 0
        self.requests.append((prop, value._obj.value, flags._obj.value))
        if prop == 207 and self.current[15][1] != 1:
            return -1
        if prop not in self.ignored:
            self.current[prop] = (value._obj.value, flags._obj.value)
        return 0

    def ofi_control_range(self, _handle, prop, *outputs):
        if prop not in self.ranges:
            return -1
        for output, value in zip(outputs, self.ranges[prop]):
            output._obj.value = value
        return 0


@pytest.fixture
def device():
    driver = _Driver()
    camera = object.__new__(mf.MediaFoundationCamera)
    camera._dll, camera._handle = driver, SimpleNamespace(value=1)
    camera._exposure_mode, camera._auto_accepted = "unchanged", None
    return camera, driver


def test_antiflicker_auto_is_driver_enum_not_com_auto(device):
    camera, driver = device
    row = camera.control_inventory()["anti_flicker"]
    assert row["options"] == {0: "Off", 1: "50 Hz", 2: "60 Hz", 3: "Automatic"}
    assert row["default"] == 2  # follows this driver, not an app default
    assert row["reported"] == 1
    assert row["supports_auto"] is False
    with pytest.raises(ValueError, match="does not support"):
        camera.change_controls({"changes": {"anti_flicker": {"mode": "auto"}}})
    result = camera.change_controls({"changes": {"anti_flicker": {"mode": "manual", "value": 3}}})
    assert driver.requests == [(109, 3, 2)]
    assert result["controls"]["anti_flicker"]["reported"] == 3
    assert result["results"]["anti_flicker"]["observed_as_requested"] is True


@pytest.mark.parametrize(("limits", "current"), [
    (None, (1, 2)),
    ((0, 3, 1, 2, 3), None),
    ((0, 4, 1, 2, 3), (1, 2)),
    ((0, 2, 0, 2, 3), (1, 2)),
    ((0, 2, 1, 3, 3), (1, 2)),
    ((0, 3, 2, 2, 3), (3, 2)),
])
def test_extended_control_not_invented_when_driver_metadata_is_incomplete(device, limits, current):
    camera, driver = device
    if limits is None:
        driver.ranges.pop(109)
    else:
        driver.ranges[109] = limits
    if current is None:
        driver.current.pop(109)
    else:
        driver.current[109] = current
    assert "anti_flicker" not in camera.control_inventory()
    with pytest.raises(ValueError, match="Unsupported"):
        camera.change_controls({"changes": {"anti_flicker": {"mode": "default"}}})
    assert not driver.requests


def test_older_driver_does_not_expose_unadvertised_flicker_auto(device):
    camera, driver = device
    driver.ranges[109] = (0, 2, 1, 1, 2)
    assert 3 not in camera.control_inventory()["anti_flicker"]["options"]
    with pytest.raises(ValueError, match="driver range"):
        camera.change_controls({"changes": {"anti_flicker": {"mode": "manual", "value": 3}}})
    assert not driver.requests


def test_low_light_uses_auto_exposure_readback_and_truthful_fallback(device):
    camera, driver = device
    assert camera.control_inventory()["low_light_compensation"]["requires_exposure_auto"]
    low_light = {"low_light_compensation": {"mode": "default"}}
    denied = camera.change_controls({"changes": low_light})
    assert denied["results"]["low_light_compensation"]["accepted_by_driver"] is False
    assert denied["controls"]["low_light_compensation"]["reported"] == 0
    assert driver.requests == [(207, 1, 2)]
    driver.requests.clear()
    enabled = camera.change_controls({"changes": {**low_light, "exposure": {"mode": "auto"}}})
    assert driver.requests == [(15, -5, 1), (207, 1, 2)]
    assert enabled["results"]["low_light_compensation"]["observed_as_requested"] is True
    assert enabled["controls"]["low_light_compensation"]["reported"] == 1
    driver.requests.clear()
    camera.change_controls({"restore_all": True})
    assert driver.requests == [(207, 1, 2), (15, -6, 2), (109, 2, 2)]


def test_flicker_driver_acceptance_is_not_proof_of_applied_change(device):
    camera, driver = device
    driver.ignored.add(109)
    result = camera.change_controls({"changes": {"anti_flicker": {"mode": "default"}}})
    assert result["results"]["anti_flicker"] == {
        "requested": 2, "requested_mode": "default", "accepted_by_driver": True,
        "observed_as_requested": False,
    }
    assert result["controls"]["anti_flicker"]["reported"] == 1
