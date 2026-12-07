"""Protected calibration route exercises synthetic recorded target luma."""

import json
from dataclasses import replace
from hashlib import sha256

import numpy as np
import pytest
import test_real_shot_marker_correspondence as scene
import test_real_shot_multiview_calibration as reference

from openflight import server
from openflight.camera import continuous_recording_routes as routes

BASE = "/api/face-impact/camera-setup/multiview-marker-correspondence"
LOCAL = {"X-OpenFlight-Camera-Setup": "1"}
DESKTOP = {**LOCAL, "X-OpenFlight-Physical-Camera": "fixture-desktop-token"}


def _recording(monkeypatch, tmp_path, *, omit=(), duplicate_target_luma_from=None, fractional=False):
    _, fit, validation = reference._case()
    _, _, target = scene._scene()
    mode = {"pixel_format": "GRAY8", "width": reference.SIZE[0], "height": reference.SIZE[1]}
    manifest = {
        "id": "target-recording", "identity": {"opened": "fixture-camera"},
        "mode": mode, "source": "native_camera_diagnostic", "frames": [],
    }
    cal, board = reference.CAMERA, reference.BOARD
    optics = {
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "recording_id": "other-optics-recording", "camera_identity": "fixture-camera",
        "mode": mode,
        "board": {
            "columns": board.columns, "rows": board.rows, "square_size_mm": board.square_size_mm,
        },
        "optics": {
            "camera_matrix": cal.camera_matrix.tolist(), "distortion": cal.distortion.tolist(),
            "fit_rms_px": cal.fit_rms_px, "held_out_rms_px": list(cal.validation_rms_px),
        },
    }
    annotations = {}
    output = bytearray()
    for key, split in (("fit_views", fit), ("validation_views", validation)):
        annotations[key] = []
        for view in split:
            index = int(view.view_id[1:])
            raw = np.full(reference.SIZE[::-1], 20 + index, dtype=np.uint8).tobytes()
            entry = _append_frame(manifest, output, index, raw)
            annotations[key].append({
                "index": index, "frame_sha256": entry["sha256"],
                "board_pixels_px": view.board_pixels_px.tolist(),
                "marker_pixels_px": {
                    name: list(map(float, pixel)) for name, pixel in view.marker_pixels_px.items()
                },
            })
    image = np.full(reference.SIZE[::-1], 20, dtype=np.uint8)
    for index, pixel in enumerate(target.marker_candidate_pixels_px):
        if index not in omit:
            x, y = np.rint(pixel).astype(int)
            if fractional:
                yy, xx = np.mgrid[y - 4:y + 5, x - 4:x + 5]
                intensity = 20 + 210 * np.exp(-((xx - pixel[0])**2 + (yy - pixel[1])**2) / 3.92)
                image[y - 4:y + 5, x - 4:x + 5] = np.rint(intensity).astype(np.uint8)
            else:
                image[y - 2:y + 3, x - 2:x + 3] = 220
    image[55:60, 65:70] = 240  # Genuine unrelated candidate, must stay unassigned.
    entry = _append_frame(manifest, output, 7, image.tobytes())
    if duplicate_target_luma_from is not None:
        # Keep the actual target-sized rim and markers; only chroma makes its
        # payload distinct from a frame already used as a held-out check.
        fit_rows = [dict(row) for row in manifest["frames"]]
        reused = annotations[duplicate_target_luma_from][-1]
        luma = bytes(output)
        manifest["frames"].clear()
        output.clear()
        for row in fit_rows:
            index, offset, size = row["index"], row["offset"], row["size"]
            source = image.tobytes() if index == reused["index"] else luma[offset:offset+size]
            entry = _append_frame(manifest, output, index, source + bytes([128 + index]) * (size // 2))
            if index != 7:
                for annotation in annotations["fit_views"] + annotations["validation_views"]:
                    if annotation["index"] == index:
                        annotation["frame_sha256"] = entry["sha256"]
        mode.update(pixel_format="NV12", format=2, numerator=210, denominator=1)
    path = tmp_path / "frames.bin"
    path.write_bytes(output)
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "fixture-desktop-token")
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(routes, "_select", lambda _, __: tmp_path)
    monkeypatch.setattr(routes, "_load_index", lambda _: manifest)
    data = {
        "id": "target-recording", "optics_candidate_json": json.dumps(optics),
        "rigid_board_attachment_confirmed": True, "annotations": annotations,
        "anchor_index": 0, "target": {
            "index": 7, "frame_sha256": entry["sha256"],
            "board_pixels_px": target.board_pixels_px.tolist(),
        },
    }
    return data, path, manifest, bytes(output)


def _append_frame(manifest, output, index, raw):
    entry = {
        "index": index, "sha256": sha256(raw).hexdigest(),
        "offset": len(output), "size": len(raw),
    }
    manifest["frames"].append(entry)
    output.extend(raw)
    return entry


def test_protected_route_suggests_only_detected_pixels(monkeypatch, tmp_path):
    data, path, manifest, original = _recording(monkeypatch, tmp_path, omit=(0,))
    client = server.app.test_client()
    assert client.post(BASE, json=data).status_code == 403
    assert client.post(BASE, json=data, headers=LOCAL).status_code == 403
    response = client.post(BASE, json=data, headers=DESKTOP)
    assert response.status_code == 200, response.json
    result = response.json
    assert result["frame_sha256"] == manifest["frames"][-1]["sha256"]
    assert result["anchor_view_id"] == "0"
    assert result["abstentions"] == [["dot-0", "no_candidate_within_gate"]]
    assert len(result["matches"]) == 4
    assert result["candidate_pixels_px"][result["unmatched_candidate_indexes"][0]] == [67, 57]
    for match in result["matches"]:
        assert match["pixel_xy"] == result["candidate_pixels_px"][match["candidate_index"]]
    assert result["evidence_class"] == "suggested_correspondence_requires_review"
    assert result["physically_validated"] is False
    assert path.read_bytes() == original


def test_route_refuses_client_candidate_pixels(monkeypatch, tmp_path):
    data, _, _, _ = _recording(monkeypatch, tmp_path)
    data["target"]["marker_candidate_pixels_px"] = [[4, 9]]
    result = server.app.test_client().post(BASE, json=data, headers=DESKTOP)
    assert result.status_code == 422
    assert "confirmed board order" in result.json["error"]


def test_route_rejects_tampered_target_bytes(monkeypatch, tmp_path):
    data, path, manifest, _ = _recording(monkeypatch, tmp_path)
    with path.open("r+b") as stream:
        stream.seek(manifest["frames"][-1]["offset"])
        stream.write(b"changed")
    result = server.app.test_client().post(BASE, json=data, headers=DESKTOP)
    assert result.status_code == 422
    assert "SHA-256" in result.json["error"]


def test_route_target_cannot_be_used_to_fit_or_validate_seed(monkeypatch, tmp_path):
    data, _, _, _ = _recording(monkeypatch, tmp_path)
    data["target"] = {
        key: value for key, value in data["annotations"]["validation_views"][-1].items()
        if key != "marker_pixels_px"
    }
    result = server.app.test_client().post(BASE, json=data, headers=DESKTOP)
    assert result.status_code == 422
    assert "different payload from all fit and held-out" in result.json["error"]


@pytest.mark.parametrize("split", ("fit_views", "validation_views"))
def test_route_rejects_target_luma_reused_from_seed_view(monkeypatch, tmp_path, split):
    data, path, _, original = _recording(monkeypatch, tmp_path, duplicate_target_luma_from=split)
    assert data["target"]["frame_sha256"] != data["annotations"][split][-1]["frame_sha256"]
    result = server.app.test_client().post(BASE, json=data, headers=DESKTOP)
    assert result.status_code == 422, result.json
    assert "luminance" in result.json["error"]
    assert path.read_bytes() == original


def test_route_refuses_overlapping_recording_analysis(monkeypatch, tmp_path):
    data, _, _, _ = _recording(monkeypatch, tmp_path)
    with routes._analysis_lock:
        result = server.app.test_client().post(BASE, json=data, headers=DESKTOP)
        assert result.status_code == 409


def test_saved_held_out_frame_cannot_anchor_model_assisted_matching():
    from openflight.camera.real_shot_recorded_correspondence import _confirmed_anchor

    annotation = {"index": 9, "board_pixels_px": [[10, 10]], "marker_pixels_px": {"A": [2, 3]}}
    with pytest.raises(ValueError, match="not the held-out"):
        _confirmed_anchor({"fit_views": [], "validation_views": [annotation]}, 9, (512, 400))

def test_target_original_supports_subpixel_suggestions_with_the_same_marker_ids(monkeypatch, tmp_path):
    data, path, _, original = _recording(monkeypatch, tmp_path, omit=(0,), fractional=True)
    response = server.app.test_client().post(BASE, json=data, headers=DESKTOP)
    assert response.status_code == 200, response.json
    result = response.json
    assert result["abstentions"] == [["dot-0", "no_candidate_within_gate"]]
    assert len(result["matches"]) == 4
    _, _, truth = scene._scene()
    for match in result["matches"]:
        index = match["candidate_index"]
        assert result["localization_basis"][index] == "original_luma_subpixel_candidate"
        number = int(match["marker_id"].split("-")[1])
        assert match["pixel_xy"] == result["candidate_pixels_px"][index]
        assert match["pixel_xy"] == pytest.approx(truth.marker_candidate_pixels_px[number], abs=.04)
    assert result["physically_validated"] is False
    assert path.read_bytes() == original


def test_refinement_cannot_add_an_id_when_original_assignment_abstained(monkeypatch, tmp_path):
    from openflight.camera import real_shot_recorded_correspondence as correspondence

    data, _, _, _ = _recording(monkeypatch, tmp_path, omit=(0,))
    client = server.app.test_client()
    baseline = client.post(BASE, json=data, headers=DESKTOP).json
    _, _, truth = scene._scene()
    original = correspondence.associate_registered_candidates

    def change_identity(*args, **kwargs):
        result = original(*args, **kwargs)
        target = args[4]
        if target.marker_candidate_pixels_px.tolist() == baseline["candidate_pixels_px"]:
            return result
        # Simulate the auxiliary fit pulling one observation over an identity
        # boundary. The original, unaltered candidate still had no dot-0.
        candidates = target.marker_candidate_pixels_px.copy()
        candidates[baseline["unmatched_candidate_indexes"][0]] = truth.marker_candidate_pixels_px[0]
        return original(*args[:4], replace(target, marker_candidate_pixels_px=candidates), **kwargs)

    monkeypatch.setattr(correspondence, "associate_registered_candidates", change_identity)
    real = correspondence._refine_candidate_pixels

    def refine(image, points):
        adjusted, labels = real(image, points)
        adjusted[0, 0] += .2
        labels[0] = "original_luma_subpixel_candidate"
        return adjusted, labels

    monkeypatch.setattr(correspondence, "_refine_candidate_pixels", refine)
    response = client.post(BASE, json=data, headers=DESKTOP)
    assert response.status_code == 200
    assert response.json == baseline
