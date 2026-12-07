"""Exercise verified NV12 bootstrap inputs and fail-closed provenance."""

import io
import json
from hashlib import sha256

import numpy as np
import pytest
import test_real_shot_multiview_calibration as fixture

from openflight.camera.real_shot_recorded_bootstrap import suggest_recording_marker_bootstrap


def _raster(view, index, *, gaussian=False, peak=195):
    image = np.full(fixture.SIZE[::-1], 10 + index, dtype=np.uint8)
    for x, y in view.marker_pixels_px.values():
        u, v = round(x), round(y)
        if gaussian:
            yy, xx = np.mgrid[v-4:v+5, u-4:u+5]
            patch = 10 + index + peak * np.exp(-.5 * ((xx-x)**2 + (yy-y)**2) / 1.15**2)
            image[v-4:v+5, u-4:u+5] = np.clip(np.rint(patch), 0, 255).astype(np.uint8)
        else:
            image[v - 2:v + 3, u - 2:u + 3] = 240
    image[50:55, 65:70] = 220
    return image.tobytes()


def _input(*, repeated=None, gaussian=False, peak=195):
    _, fit, _ = fixture._case()
    width, height = fixture.SIZE
    mode = {"width": width, "height": height, "pixel_format": "NV12",
            "format": 2, "numerator": 30, "denominator": 1}
    manifest = {"id": "club-fixture", "identity": {"opened": "synthetic"},
                "mode": mode, "frames": []}
    optics = {
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "recording_id": "independent-optics", "camera_identity": "synthetic", "mode": mode,
        "board": {"columns": fixture.BOARD.columns, "rows": fixture.BOARD.rows,
                  "square_size_mm": fixture.BOARD.square_size_mm},
        "optics": {
            "camera_matrix": fixture.CAMERA.camera_matrix.tolist(),
            "distortion": fixture.CAMERA.distortion.tolist(),
            "fit_rms_px": fixture.CAMERA.fit_rms_px,
            "held_out_rms_px": list(fixture.CAMERA.validation_rms_px),
        },
    }
    stream, annotations = io.BytesIO(), []
    for index, view in enumerate(fit):
        luma = _raster(fit[0], 0) if repeated is not None and index == 1 else _raster(view, index, gaussian=gaussian, peak=peak)
        chroma = 0 if repeated == "payload" and index == 1 else index
        payload = luma + bytes([chroma + 128]) * (width * height // 2)
        digest = sha256(payload).hexdigest()
        manifest["frames"].append({
            "index": index, "offset": stream.tell(), "size": len(payload), "sha256": digest,
        })
        stream.write(payload)
        annotations.append({
            "index": index, "frame_sha256": digest,
            "board_pixels_px": view.board_pixels_px.tolist(),
        })
    data = {
        "id": manifest["id"], "rigid_board_attachment_confirmed": True,
        "optics_candidate_json": json.dumps(optics), "target_fit_views": annotations[1:],
        "anchor": {
            **annotations[0],
            "marker_pixels_px": {
                key: list(map(float, pixel)) for key, pixel in fit[0].marker_pixels_px.items()
            },
        },
    }
    return stream, manifest, data


def test_returns_just_exact_detected_fit_suggestions():
    stream, manifest, data = _input()
    before = stream.getvalue()
    result = suggest_recording_marker_bootstrap(stream, manifest, data)
    assert len(result["suggested_observations"]) == 15
    assert not result["abstentions"]
    assert not result["physically_validated"]
    assert result["independent_held_out_required"]
    assert result["evidence_class"] == "bootstrap_fit_suggestion_requires_review"
    assert result["anchor_index"] == 0
    assert result["anchor_frame_sha256"] == manifest["frames"][0]["sha256"]
    targets = {str(frame["index"]): frame for frame in result["target_frames"]}
    for item in result["suggested_observations"]:
        target = targets[item["view_id"]]
        assert target["frame_sha256"] == manifest["frames"][target["index"]]["sha256"]
        assert tuple(target["candidate_pixels_px"][item["candidate_index"]]) == item["pixel_xy"]
        assert item["pixel_xy"] != (67.0, 52.0)
    assert stream.getvalue() == before


@pytest.mark.parametrize(("repeat", "message"), [
    ("payload", "payloads must be distinct"),
    ("luma", "luminance must be distinct"),
])
def test_rejects_duplicate_payload_or_luma(repeat, message):
    stream, manifest, data = _input(repeated=repeat)
    with pytest.raises(ValueError, match=message):
        suggest_recording_marker_bootstrap(stream, manifest, data)


@pytest.mark.parametrize(("case", "message"), [
    ("camera", "same camera and native mode"),
    ("board", "rigidly attached"),
    ("held-out", "independent validation"),
    ("target-dots", "confirmed board order"),
    ("tampered-payload", "SHA-256"),
    ("bad-hash", "match the saved frame"),
])
def test_rejects_unbound_observations(case, message):
    stream, manifest, data = _input()
    if case == "camera":
        manifest["identity"]["opened"] = "wrong device"
    elif case == "board":
        data["rigid_board_attachment_confirmed"] = False
    elif case == "held-out":
        data["validation_views"] = []
    elif case == "target-dots":
        data["target_fit_views"][0]["marker_candidate_pixels_px"] = [[14, 40]]
    elif case == "tampered-payload":
        stream.seek(manifest["frames"][2]["offset"])
        stream.write(b"changed")
    elif case == "bad-hash":
        data["anchor"]["frame_sha256"] = "0" * 64
    with pytest.raises(ValueError, match=message):
        suggest_recording_marker_bootstrap(stream, manifest, data)


def test_protected_bootstrap_route_is_read_only_and_uses_analysis_lock(monkeypatch, tmp_path):
    from openflight import server
    from openflight.camera import continuous_recording_routes as routes

    stream, manifest, data = _input()
    manifest["source"] = "native_camera_diagnostic"
    path = tmp_path / "frames.bin"
    original = stream.getvalue()
    path.write_bytes(original)
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "fixture-portable-token")
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(routes, "_select", lambda _, identifier: tmp_path if identifier == manifest["id"] else None)
    monkeypatch.setattr(routes, "_load_index", lambda _: manifest)
    client = server.app.test_client()
    url = "/api/face-impact/camera-setup/multiview-marker-bootstrap"
    local = {"X-OpenFlight-Camera-Setup": "1"}
    desktop = {**local, "X-OpenFlight-Physical-Camera": "fixture-portable-token"}
    assert client.post(url, json=data).status_code == 403
    assert client.post(url, json=data, headers=local).status_code == 403
    with routes._analysis_lock:
        assert client.post(url, json=data, headers=desktop).status_code == 409
    response = client.post(url, json=data, headers=desktop)
    assert response.status_code == 200, response.json
    assert len(response.json["suggested_observations"]) == 15
    assert response.json["independent_held_out_required"]
    assert response.json["physically_validated"] is False
    assert list(tmp_path.iterdir()) == [path]
    assert path.read_bytes() == original



@pytest.mark.parametrize(("peak", "basis"), [
    (195, "original_luma_subpixel_candidate"),
    (360, "clipped_luma_wings_subpixel_candidate"),
])
def test_fit_proposals_use_qualified_subpixel_centers_and_retain_weighted_clutter_provenance(peak, basis):
    stream, manifest, data = _input(gaussian=True, peak=peak)
    before = stream.getvalue()
    result = suggest_recording_marker_bootstrap(stream, manifest, data)
    assert len(result["suggested_observations"]) == 15
    assert result["independent_held_out_required"] is True
    targets = {str(frame["index"]): frame for frame in result["target_frames"]}
    _, fit, _ = fixture._case()
    refined = 0
    for item in result["suggested_observations"]:
        target = targets[item["view_id"]]
        method = target["localization_basis"][item["candidate_index"]]
        assert method in (basis, "component_weighted_centroid")
        refined += method == basis
        expected = fit[target["index"]].marker_pixels_px[item["marker_id"]]
        assert item["pixel_xy"] == pytest.approx(expected, abs=.025)
        clutter_index = target["candidate_pixels_px"].index([67., 52.])
        assert target["localization_basis"][clutter_index] == "component_weighted_centroid"
    if peak == 195:
        assert refined == 15
    else:
        # Some subpixel phases lack the required support; don't force a refinement.
        assert 8 <= refined < 15
    assert stream.getvalue() == before
