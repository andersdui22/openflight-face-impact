"""Exercise in-app checkerboard suggestions with actual synthetic rasters."""

import io
import json
from hashlib import sha256

import numpy as np
import pytest

pytest.importorskip("cv2")
from openflight.camera.real_shot_board_annotation import assist_recording_board_annotation  # noqa: E402


def _fixture(columns=6, rows=5, *, has_board=True):
    size = 40
    canvas = np.full((400, 480), 215, dtype=np.uint8)
    if has_board:
        for row in range(rows + 1):
            for col in range(columns + 1):
                y, x = 70 + row * size, 90 + col * size
                canvas[y:y + size, x:x + size] = 255 * ((row + col) % 2)
    payload = canvas.tobytes()
    width, height = canvas.shape[::-1]
    mode = {"pixel_format": "GRAY8", "width": width, "height": height}
    optics = {
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "recording_id": "separate-intrinsics", "camera_identity": "fixture",
        "mode": mode,
        "board": {"columns": columns, "rows": rows, "square_size_mm": 14.0},
        "optics": {
            "camera_matrix": [[500, 0, width / 2], [0, 500, height / 2], [0, 0, 1]],
            "distortion": [0.0] * 5, "fit_rms_px": 0.1, "held_out_rms_px": [0.2, 0.3, 0.4],
        },
    }
    manifest = {
        "id": "test-board-annotation", "mode": mode, "identity": {"opened": "fixture"},
        "frames": [{
            "index": 10, "sha256": sha256(payload).hexdigest(),
            "offset": 6, "size": len(payload),
        }],
    }
    data = {"index": 10, "optics_candidate_json": json.dumps(optics)}
    return io.BytesIO(b"prefix" + payload + b"suffix"), manifest, data


@pytest.mark.parametrize(("columns", "rows", "choices_count"), [(6, 5, 4), (5, 5, 8)])
def test_returns_all_consistent_choices_from_immutable_raster(columns, rows, choices_count):
    stream, manifest, data = _fixture(columns, rows)
    annotation = assist_recording_board_annotation(stream, manifest, data)
    assert annotation["index"] == 10
    assert annotation["frame_sha256"] == manifest["frames"][0]["sha256"]
    assert annotation["image_size"] == [480, 400]
    assert annotation["requires_orientation_confirmation"]
    choices = annotation["board_choices"]
    assert len(choices) == choices_count
    origins = {tuple(choice["origin_px"]) for choice in choices}
    assert len(origins) == 4
    reference = {tuple(pixel) for pixel in choices[0]["board_pixels_px"]}
    assert len(reference) == columns * rows
    for choice in choices:
        coordinates = choice["board_pixels_px"]
        assert {tuple(pixel) for pixel in coordinates} == reference
        assert coordinates[0] == choice["origin_px"]
        assert coordinates[columns - 1] == choice["positive_x_corner_px"]
        assert coordinates[(rows - 1) * columns] == choice["positive_y_corner_px"]
    origin_match = [
        choice for choice in choices
        if np.allclose(choice["origin_px"], [129.5, 109.5], atol=0.25)
        and np.allclose(choice["positive_x_corner_px"], [129.5 + (columns - 1) * 40, 109.5], atol=0.25)
    ]
    assert len(origin_match) == 1
    assert "board_pixels_px" not in annotation


def test_rejects_an_image_without_complete_board():
    stream, manifest, data = _fixture(has_board=False)
    with pytest.raises(ValueError, match="No complete checkerboard"):
        assist_recording_board_annotation(stream, manifest, data)


@pytest.mark.parametrize("index", [0, 10.0, False, "10"])
def test_requires_exact_existing_integer_index(index):
    stream, manifest, data = _fixture()
    data["index"] = index
    with pytest.raises(ValueError, match="existing frame index"):
        assist_recording_board_annotation(stream, manifest, data)


def test_checks_payload_hash_before_decoding(monkeypatch):
    stream, manifest, data = _fixture()
    stream.seek(6)
    stream.write(b"BAD")

    def unexpected_decode(*_):
        pytest.fail("decoding should not happen before the selected payload hash verifies")

    monkeypatch.setattr("openflight.camera.real_shot_board_annotation.decode_recorded_luma", unexpected_decode)
    with pytest.raises(ValueError, match="SHA-256"):
        assist_recording_board_annotation(stream, manifest, data)


def test_requires_matching_optics_provenance():
    stream, manifest, data = _fixture()
    manifest["identity"]["opened"] = "another-camera"
    with pytest.raises(ValueError, match="same camera and native mode"):
        assist_recording_board_annotation(stream, manifest, data)


def test_annotation_route_keeps_existing_recording_authorization(monkeypatch, tmp_path):
    from openflight.camera import continuous_recording_routes as routes

    stream, manifest, data = _fixture()
    path = tmp_path / "synthetic-recording"
    path.mkdir()
    original = stream.getvalue()
    (path / "frames.bin").write_bytes(original)
    manifest["source"] = "native_camera_diagnostic"
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(routes, "_select", lambda _, __: path)
    monkeypatch.setattr(routes, "_load_index", lambda _: manifest)
    denied = routes.recording_action("multiview-board-annotation", None, data, physical_authorized=False)
    assert denied[1] == 403
    result = routes.recording_action("multiview-board-annotation", None, data, physical_authorized=True)
    assert result["frame_sha256"] == manifest["frames"][0]["sha256"]
    assert result["requires_orientation_confirmation"]
    assert (path / "frames.bin").read_bytes() == original


def test_reuses_matching_axes_but_keeps_physical_confirmation():
    stream, manifest, data = _fixture()
    old = assist_recording_board_annotation(stream, manifest, data)
    expected = sha256(np.asarray(
        old["board_choices"][2]["board_pixels_px"], dtype="<f8",
    ).tobytes()).hexdigest()
    repaired = assist_recording_board_annotation(stream, manifest, {
        **data, "ordered_board_pixels_sha256": expected, "club_board_square_size_mm": 20,
    })
    assert repaired["matched_board_orientation"] == 2
    assert repaired["requires_orientation_confirmation"]
    with pytest.raises(ValueError, match="Frame 10: saved checkerboard orientation"):
        assist_recording_board_annotation(stream, manifest, {**data, "ordered_board_pixels_sha256": "0"*64})
