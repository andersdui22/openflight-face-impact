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


def test_sequence_preview_reports_distinct_luma_without_changing_buffer_or_legacy_route(monkeypatch):
    from hashlib import sha256

    from openflight import server
    from openflight.camera.triggered_buffer import CameraFrame, TriggeredFrameBuffer

    ring = TriggeredFrameBuffer(3, 3, capacity=60)
    images = [np.full((48, 64), code, dtype=np.uint8) for code in (10, 10, 11, 12)]
    images[-1][12:16, 14:18] = 252
    for index, image in enumerate(images):
        ring.add_frame(CameraFrame(image, index, index * 1_000_000, 0, 0,
                                  driver_sample={"delivery_sequence": index}))
    identity = ring.session_id
    camera = SimpleNamespace(
        is_running=True, delivery_stale=False, reported_native_mode={"numerator": 210, "denominator": 1},
        ring=ring, delivered_fps=199, native_diagnostics={},
        identity_diagnostics={"opened": "test-private-camera", "backend": "media_foundation",
                              "status": "handle_match"},
    )
    monkeypatch.setattr(server, "windows_usb_runtime", camera)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "quality-test")
    client = server.app.test_client()
    request = "/api/camera/preview.jpg?quality=sequence"
    auth = {"X-OpenFlight-Physical-Camera": "quality-test"}
    assert client.get(request).status_code == 403
    response = client.get(request, headers=auth)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert response.json["source"] == "recent_raw_preview_frames"
    assert response.json["sequence"]["unique_frames"] == 3
    assert response.json["sequence"]["distinct_luma_sha256"] == [
        sha256(image.tobytes()).hexdigest() for image in images[1:]
    ]
    first_scope = response.json["sequence"]["comparison_scope"]
    assert len(first_scope) == 64 and "test-private-camera" not in response.text
    camera.reported_native_mode = {"numerator": 120, "denominator": 1}
    assert client.get(request, headers=auth).json["sequence"]["comparison_scope"] != first_scope
    camera.identity_diagnostics["status"] = "unverified"
    assert "comparison_scope" not in client.get(request, headers=auth).json["sequence"]
    assert response.json["sequence"]["repeated_sampled_frames"] == 1
    assert response.json["sequence"]["host_window_ms"] == 3
    assert response.json["sequence"]["near_ceiling_frame_count"] == 0
    assert response.json["sequence"]["near_ceiling_marker_candidate_counts"] == [0, 0, 1]
    assert ring.buffered_frames == 4 and ring.session_id == identity
    assert ring.latest_frame.image is images[-1]
    assert not ring.capture_busy


def test_reports_exact_raw_floor_without_equating_sparse_dots_with_uniform_image():
    image = np.ones((120, 160), dtype=np.uint8)
    image[18:21, 21:24] = 220
    image.setflags(write=False)
    options = PreviewView()

    def inspect(luma):
        return assess_camera_preview(
            luma, options, host_fps=None, nominal_fps=None, payload_window=None,
        )

    sparse = inspect(image)
    assert sparse["luma"]["floor_code_fraction"] == (image.size - 9) / image.size
    assert sparse["luma"]["uniform_code"] is None
    assert any("IR dots may still be visible" in note for note in sparse["suggestions"])
    flat = inspect(np.ones_like(image))
    assert flat["luma"]["floor_code_fraction"] == 1
    assert flat["luma"]["uniform_code"] == 1
    assert any("no spatial detail" in note for note in flat["suggestions"])
    dark_ir = inspect(np.maximum(image, 10))
    assert dark_ir["luma"]["near_black_fraction"] > .99
    assert dark_ir["luma"]["floor_code_fraction"] == 0
    assert dark_ir["luma"]["uniform_code"] is None
    assert not any("floor codes" in note for note in dark_ir["suggestions"])
