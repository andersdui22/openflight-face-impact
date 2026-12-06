"""Reproject oriented corner evidence from real synthetic rasters via the recording API."""

import json
from hashlib import sha256

import numpy as np
import pytest

from openflight import server
from openflight.camera import continuous_recording_routes as routes
from openflight.camera.continuous_recording import CHECKERBOARD_PURPOSE

cv = pytest.importorskip("cv2")
from openflight.camera.real_shot_board_annotation import assist_recording_board_annotation  # noqa: E402

BOARD = {"columns": 7, "rows": 5, "square_size_mm": 15.}
PATTERN = np.pad(np.repeat(np.repeat(
    (np.indices((6, 8)).sum(axis=0) % 2).astype(np.uint8) * 255, 40, axis=0,
), 40, axis=1), 40, constant_values=255)


def _project(xyz, matrix, rotation, translation):
    return cv.projectPoints(
        np.asarray(xyz, dtype=float), cv.Rodrigues(rotation)[0],
        translation, matrix, np.zeros(5),
    )[0].reshape(-1, 2)


def _clip(tmp, camera, size, matrix, relative):
    mode = {"pixel_format": "GRAY8", "width": size[0], "height": size[1]}
    optics = json.dumps({
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "recording_id": f"separate-intrinsics-{camera}", "camera_identity": camera,
        "mode": mode, "board": BOARD,
        "optics": {"camera_matrix": matrix.tolist(), "distortion": [0.] * 5,
                   "fit_rms_px": .12, "held_out_rms_px": [.13, .14, .15]},
    })
    recording_id = sha256(camera.encode()).hexdigest()[:32]
    path = tmp / recording_id
    path.mkdir()
    relative_rotation, relative_translation = relative
    frames, targets = [], []
    manifest = {"schema": "openflight-continuous-v1", "id": recording_id, "mode": mode, "identity": {"opened": camera},
                "frames": frames, "capture_purpose": CHECKERBOARD_PURPOSE,
                "source": "native_camera_diagnostic"}
    with (path / "frames.bin").open("wb") as stream:
        for i, rot in enumerate(((.22, .13, .06), (.17, -.23, -.04), (-.18, .27, .12),
                                 (.24, -.16, .09), (-.25, .17, -.18))):
            rotation = relative_rotation @ cv.Rodrigues(np.array(rot))[0]
            translation = relative_rotation @ np.array([-48. + 8*i, -43. + 7*i, 485. + 35*i])
            translation += relative_translation
            edge_xyz = np.array([[-15, -15, 0], [105, -15, 0],
                                 [105, 75, 0], [-15, 75, 0]])
            edge_px = _project(edge_xyz, matrix, rotation, translation).astype(np.float32)
            source = np.array([[39.5, 39.5], [359.5, 39.5], [359.5, 279.5], [39.5, 279.5]],
                              dtype=np.float32)
            homography = cv.getPerspectiveTransform(source, edge_px)
            image = cv.warpPerspective(PATTERN, homography, size, borderValue=255)
            payload = image.tobytes()
            frames.append({"index": i, "offset": stream.tell(), "size": len(payload),
                           "sha256": sha256(payload).hexdigest()})
            stream.write(payload)
            targets.append(_project([[0, 0, 0], [90, 0, 0]], matrix, rotation, translation))
    selected = []
    with (path / "frames.bin").open("rb") as stream:
        for panel, target in zip(frames, targets, strict=True):
            info = assist_recording_board_annotation(stream, manifest, {
                "index": panel["index"], "optics_candidate_json": optics,
            })
            scores = [np.linalg.norm(np.array([choice["origin_px"], choice["positive_x_corner_px"]])
                                     - target) for choice in info["board_choices"]]
            selected.append({"index": info["index"], "frame_sha256": info["frame_sha256"],
                             "orientation_choice": int(np.argmin(scores))})
    return path, manifest, optics, selected


@pytest.fixture
def archives(tmp_path, monkeypatch):
    first = _clip(tmp_path, "primary", (640, 480), np.array(
        [[670., 0, 320.], [0, 670., 240.], [0, 0, 1.]]), (np.eye(3), np.zeros(3)))
    truth = cv.Rodrigues(np.array([.15, -.15, .08]))[0], np.array([-65., 42., 33.])
    second = _clip(tmp_path, "overhead", (960, 720), np.array(
        [[1150., 0, 480.], [0, 1140., 360.], [0, 0, 1.]]), truth)
    manifests = {entry[0]: entry[1] for entry in (first, second)}
    for directory, manifest in manifests.items():
        rows = manifest["frames"]
        meta = {key: value for key, value in manifest.items() if key != "frames"}
        (directory / "recording.json").write_text(json.dumps(meta), encoding="utf-8")
        (directory / "frames.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8",
        )
        (directory / "result.json").write_text(
            json.dumps({"state": "complete", "written": len(rows)}), encoding="utf-8",
        )
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-token")
    pairs = [{"primary": a, "secondary": b, "same_static_board_and_order_confirmed": True}
             for a, b in zip(first[3], second[3], strict=True)]
    return dict(id=first[0].name, secondary_id=second[0].name,
                measured_pitch_confirmed=True, fit_pairs=pairs[:3], held_out_pairs=pairs[3:],
                primary_optics_candidate_json=first[2], secondary_optics_candidate_json=second[2]), truth


def test_recording_review_uses_exact_frames_and_does_not_save_or_enable_fusion(archives, tmp_path):
    data, truth = archives
    before = {p: sha256(p.read_bytes()).digest() for p in tmp_path.glob("*/*")}
    endpoint = "/api/face-impact/camera-setup/static-camera-pair-review"
    client = server.app.test_client()
    headers = {"X-OpenFlight-Camera-Setup": "1"}
    assert client.post(endpoint, json=data, headers=headers).status_code == 403
    headers["X-OpenFlight-Physical-Camera"] = "test-token"
    reply = client.post(endpoint, json=data, headers=headers)
    assert reply.status_code == 200, reply.json
    assert reply.headers["Cache-Control"] == "no-store"
    result = reply.json
    assert np.linalg.norm(result["translation_mm"] - truth[1]) < 1.
    assert result["held_out"][1]["secondary_frame_sha256"] == data["held_out_pairs"][1]["secondary"]["frame_sha256"]
    assert not result["physically_validated"]
    assert not result["eligible_for_live_impact"]
    assert not result["exposure_sync_verified"]
    assert before == {p: sha256(p.read_bytes()).digest() for p in tmp_path.glob("*/*")}


def test_mismatched_hash_and_actual_payload_corruption_fail(archives, tmp_path):
    data, _truth = archives
    first = data["fit_pairs"][0]["primary"]
    given = first["frame_sha256"]
    first["frame_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="hash does not match"):
        routes.recording_action("static-camera-pair-review", None, data, physical_authorized=True)
    first["frame_sha256"] = given
    with (tmp_path / data["id"] / "frames.bin").open("rb+") as payload:
        payload.write(b"x")
    with pytest.raises(ValueError, match="SHA-256"):
        routes.recording_action("static-camera-pair-review", None, data, physical_authorized=True)


def test_partial_recording_is_not_static_evidence(archives, tmp_path):
    data, _truth = archives
    (tmp_path / data["secondary_id"] / "result.json").write_text(
        json.dumps({"state": "partial", "written": 4}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="finalized local checkerboard"):
        routes.recording_action("static-camera-pair-review", None, data, physical_authorized=True)


def test_sequential_short_clips_can_supply_individual_static_pairs(archives, tmp_path):
    data, truth = archives
    selection = data["held_out_pairs"][0]["secondary"]
    original = tmp_path / data["secondary_id"]
    alternate_id = "f" * 32
    alternate = tmp_path / alternate_id
    alternate.mkdir()
    manifest = json.loads((original / "recording.json").read_text(encoding="utf-8"))
    manifest["id"] = alternate_id
    entry = json.loads((original / "frames.jsonl").read_text(encoding="utf-8")
                       .splitlines()[selection["index"]])
    with (original / "frames.bin").open("rb") as stream:
        stream.seek(entry["offset"])
        payload = stream.read(entry["size"])
    (alternate / "frames.bin").write_bytes(payload)
    entry.update(index=0, offset=0)
    (alternate / "frames.jsonl").write_text(json.dumps(entry) + "\n", encoding="utf-8")
    (alternate / "recording.json").write_text(json.dumps(manifest), encoding="utf-8")
    (alternate / "result.json").write_text(
        json.dumps({"state": "complete", "written": 1}), encoding="utf-8"
    )
    selection.update(recording_id=alternate_id, index=0)
    result, status, _headers = routes.recording_action(
        "static-camera-pair-review", None, data, physical_authorized=True)
    assert status == 200 and np.linalg.norm(result["translation_mm"] - truth[1]) < 1.
    reviewed = result["held_out"][0]
    assert reviewed["secondary_source"] == {"recording_id": alternate_id, "index": 0}
    assert reviewed["secondary_frame_sha256"] == entry["sha256"]
    selection.update(recording_id=data["id"])
    with pytest.raises(ValueError, match="same camera and native mode"):
        routes.recording_action("static-camera-pair-review", None, data, physical_authorized=True)
