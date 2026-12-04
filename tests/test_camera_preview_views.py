"""Diagnostic views must not change capture evidence or each other's thresholds."""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.camera_preview_views import (
    PreviewView,
    preview_view_options,
    render_preview_view,
)

# pylint: disable=no-member


@pytest.fixture
def scene():
    """A low-contrast ball, separate face outline, and bright marker."""
    image = np.full((120, 160), 52, dtype=np.uint8)
    cv.circle(image, (35, 44), 13, 118, -1)
    cv.rectangle(image, (76, 57), (136, 91), 146, -1)
    cv.circle(image, (100, 72), 2, 235, -1)
    image.setflags(write=False)
    return image


def test_default_preview_preserves_source(scene):
    assert render_preview_view(scene, PreviewView()) is scene


def test_independent_filters_and_immutable_source(scene):
    before = scene.tobytes()
    markers = render_preview_view(scene, PreviewView("marker"))
    assert markers[72, 100] == 255 and markers[44, 35] == 0
    assert not np.any(render_preview_view(scene, PreviewView("marker", marker_level=250)))
    assert np.array_equal(markers, render_preview_view(scene, PreviewView("marker", ball_edge=200, face_edge=200)))
    ball = render_preview_view(scene, PreviewView("ball", ball_edge=40))
    assert np.any(ball[28:59, 20:51]) and ball[44, 35] == 0
    assert np.array_equal(ball, render_preview_view(scene, PreviewView("ball", marker_level=254, ball_edge=40)))
    tracking = render_preview_view(scene, PreviewView("tracking", ball_edge=40))
    assert tuple(tracking[72, 100]) == (0, 255, 255)
    assert np.any(tracking[29:59, 20:51, 0] > tracking[29:59, 20:51, 2])
    calibration = render_preview_view(scene, PreviewView("calibration", face_edge=60))
    assert calibration[74, 106, 1] > calibration[74, 106, 0]
    assert scene.tobytes() == before


def test_view_options_are_cache_keys():
    assert preview_view_options({}) == PreviewView()
    assert len({preview_view_options({"view": "ball", "ball_edge": str(value)}) for value in (10, 90, 200)}) == 3


@pytest.mark.parametrize("query", [
    {"view": "unknown"}, {"marker_level": "255"}, {"ball_edge": "0"}, {"face_edge": "nan"},
])
def test_bad_options_rejected(query):
    with pytest.raises(ValueError):
        preview_view_options(query)


def test_filtered_preview_uses_existing_capability_and_unmodified_buffer(monkeypatch, scene):
    """Use the Windows preview method and Flask route without opening a device."""
    from types import SimpleNamespace
    from unittest.mock import Mock

    from openflight import server
    from openflight.camera.windows_usb import WindowsUsbCamera

    source = SimpleNamespace(
        is_running=True, _stop=SimpleNamespace(is_set=lambda: False), delivery_stale=False,
        reported_native_mode={"width": 160}, ring=SimpleNamespace(
            latest_frame=SimpleNamespace(image=scene), capture_capacity=None,
        ),
    )
    source.capture_preview_jpeg = Mock(
        side_effect=lambda **kwargs: WindowsUsbCamera.capture_preview_jpeg(source, **kwargs),
    )
    monkeypatch.setattr(server, "windows_usb_runtime", source)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-camera-capability")
    client = server.app.test_client()
    headers = {"X-OpenFlight-Physical-Camera": "test-camera-capability"}
    url = "/api/camera/preview.jpg"
    before = scene.tobytes()
    assert client.get(url + "?view=marker").status_code == 403
    assert client.get(url + "?view=marker&marker_level=nan", headers=headers).status_code == 400
    source.capture_preview_jpeg.assert_not_called()
    original = client.get(url, headers=headers)
    filtered = client.get(url + "?view=marker", headers=headers)
    assert original.status_code == filtered.status_code == 200
    assert original.data != filtered.data
    image = cv.imdecode(np.frombuffer(filtered.data, np.uint8), cv.IMREAD_GRAYSCALE)
    assert image[72, 100] > 200 and image[44, 35] < 15
    assert client.get(url, headers=headers).data == original.data
    assert scene.tobytes() == before
