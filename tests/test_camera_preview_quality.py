"""Recommendations are read-only and conservative about what a single frame shows."""

from types import SimpleNamespace

import cv2 as cv
import numpy as np

from openflight.camera.camera_preview_quality import assess_camera_preview
from openflight.camera.camera_preview_views import PreviewView

# pylint: disable=no-member


def test_reports_darkness_and_playback_limitations_without_claiming_sensor_timing():
    frame = np.ones((120, 160), dtype=np.uint8)
    for x, y in ((22, 23), (85, 21), (58, 68), (92, 83)):
        cv.circle(frame, (x, y), 2, 185, -1)
    original = frame.tobytes()
    frame.setflags(write=False)
    report = assess_camera_preview(
        frame, PreviewView(), host_fps=108.5, nominal_fps=210,
        payload_window={"frames": 32, "unique": 14, "repeated": 18},
    )
    assert report["luma"]["median"] == 1
    assert report["host_delivery_fps"] == 108.5
    assert report["marker_candidates"] == 0
    assert report["preview_suggestions"] == {"marker_level": 180}
    assert "motion blur, exposure duration" in report["limitations"]
    assert any("byte-identical" in note for note in report["suggestions"])
    assert any("below the advertised" in note for note in report["suggestions"])
    assert frame.tobytes() == original


def test_does_not_invent_unique_marker_pattern_in_solid_saturated_image():
    report = assess_camera_preview(
        np.full((120, 160), 255, dtype=np.uint8),
        PreviewView(), host_fps=None, nominal_fps=None, payload_window=None,
    )
    assert report["luma"]["near_ceiling_fraction"] == 1
    assert not report["preview_suggestions"]
    assert report["host_delivery_fps"] is None
    assert report["round_contour_candidates"] == 0


def test_quality_route_requires_existing_token_and_active_frame(monkeypatch):
    from openflight import server

    camera = SimpleNamespace(
        is_running=True, delivery_stale=False, reported_native_mode={"numerator": 210, "denominator": 1},
        ring=SimpleNamespace(latest_frame=None), delivered_fps=199,
        native_diagnostics={"payload_window": {"frames": 8, "unique": 8, "repeated": 0}},
    )
    monkeypatch.setattr(server, "windows_usb_runtime", camera)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "quality-test")
    client = server.app.test_client()
    request = "/api/camera/preview.jpg?quality=1"
    auth = {"X-OpenFlight-Physical-Camera": "quality-test"}
    assert client.get(request).status_code == 403
    assert client.get(request, headers=auth).status_code == 409
    camera.ring.latest_frame = SimpleNamespace(image=np.ones((120, 160), dtype=np.uint8))
    result = client.get(request, headers=auth)
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert result.json["source"] == "one_raw_preview_frame"
    assert result.json["advertised_mode_fps"] == 210
