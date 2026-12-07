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


def _payload(image, mode):
    luma = image.tobytes()
    return luma + bytes([128]) * (image.size // 2) if mode["pixel_format"] == "NV12" else luma


def _clip(tmp, camera, size, matrix, relative, *, nv12=False):
    mode = {"pixel_format": "GRAY8", "width": size[0], "height": size[1]}
    if nv12:
        mode.update(pixel_format="NV12", numerator=60, denominator=1, format=2)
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
            payload = _payload(image, mode)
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
def archives(tmp_path, monkeypatch, request):
    mode = getattr(request, "param", False)
    nv12 = bool(mode)
    first = _clip(tmp_path, "primary", (640, 480), np.array(
        [[670., 0, 320.], [0, 670., 240.], [0, 0, 1.]]), (np.eye(3), np.zeros(3)), nv12=nv12)
    truth = cv.Rodrigues(np.array([.15, -.15, .08]))[0], np.array([-65., 42., 33.])
    if mode == "converging":
        center = np.array([3., 1., 350.])
        rotation = cv.Rodrigues(np.array([0., .22, 0.]))[0]
        truth = rotation, center - rotation @ center
        size = (640, 480)
        matrix = np.array([[670., 0, 320.], [0, 670., 240.], [0, 0, 1.]])
    else:
        size = (960, 720)
        matrix = np.array([[1150., 0, 480.], [0, 1140., 360.], [0, 0, 1.]])
    second = _clip(tmp_path, "overhead", size, matrix, truth, nv12=nv12)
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



def test_static_pitch_override_keeps_original_optics_but_changes_board_scale(archives):
    data, truth = archives
    secondary_optics = json.loads(data["secondary_optics_candidate_json"])
    secondary_optics["board"]["square_size_mm"] = 25.
    data["secondary_optics_candidate_json"] = json.dumps(secondary_optics)
    endpoint = "/api/face-impact/camera-setup/static-camera-pair-review"
    headers = {"X-OpenFlight-Camera-Setup": "1", "X-OpenFlight-Physical-Camera": "test-token"}
    client = server.app.test_client()
    assert client.post(endpoint, json=data, headers=headers).status_code == 422

    override = {**data, "board_square_size_mm": 20}
    reply = client.post(endpoint, json=override, headers=headers)
    assert reply.status_code == 200, reply.json
    result = reply.json
    assert result["board"] == {**BOARD, "square_size_mm": 20}
    assert np.linalg.norm(result["translation_mm"] - truth[1] * (20. / 15.)) < 1.4
    np.testing.assert_allclose(result["rotation"], truth[0], atol=.02)
    for side in ("primary", "secondary"):
        assert result[f"{side}_binding"][2] == sha256(data[f"{side}_optics_candidate_json"].encode()).hexdigest()
    assert not result["physically_validated"]
    assert not result["eligible_for_live_impact"]
    assert not result["exposure_sync_verified"]
    assert client.post(endpoint, json={**override, "measured_pitch_confirmed": False}, headers=headers).status_code == 422
    assert client.post(endpoint, json={**override, "board_square_size_mm": True}, headers=headers).status_code == 422

    secondary_optics["board"]["columns"] -= 1
    override["secondary_optics_candidate_json"] = json.dumps(secondary_optics)
    invalid = client.post(endpoint, json=override, headers=headers)
    assert invalid.status_code == 422
    assert "same checkerboard corner dimensions" in invalid.json["error"]


def test_static_route_opt_in_fit_sensitivity_is_not_a_measurement(archives):
    data, _ = archives
    endpoint = "/api/face-impact/camera-setup/static-camera-pair-review"
    headers = {
        "X-OpenFlight-Camera-Setup": "1",
        "X-OpenFlight-Physical-Camera": "test-token",
    }
    client = server.app.test_client()
    baseline = client.post(endpoint, json=data, headers=headers)
    response = client.post(endpoint, json={**data, "include_fit_sensitivity": True}, headers=headers)
    assert response.status_code == baseline.status_code == 200
    output = response.json
    assert output.pop("fit_sensitivity") == {
        "status": "needs_four_to_six_fit_pairs",
        "attempted": 0, "supported": 0, "unresolved_pair_ids": [],
        "max_relative_rotation_delta_deg": None, "max_secondary_center_delta_mm": None,
    }
    assert baseline.json == output
    assert not output["physically_validated"] and not output["exposure_sync_verified"]
    assert client.post(endpoint, json={**data, "include_fit_sensitivity": "true"}, headers=headers).status_code == 422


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


def _stationary_ball_clip(root, optics_json, center, *, radius_mm=21.35, contrast=155):
    optics = json.loads(optics_json)
    mode = optics["mode"]
    camera = optics["camera_identity"]
    matrix = np.asarray(optics["optics"]["camera_matrix"])
    length = np.linalg.norm(center)
    axis = center / length
    right = np.cross((0., 1., 0.), axis)
    right /= np.linalg.norm(right)
    down = np.cross(axis, right)
    angles = np.linspace(0., 2 * np.pi, 96, endpoint=False)
    alpha = np.arcsin(radius_mm / length)
    rays = np.cos(alpha) * axis + np.sin(alpha) * (
        np.cos(angles)[:, None] * right + np.sin(angles)[:, None] * down
    )
    rim = _project(rays, matrix, np.eye(3), np.zeros(3))
    shape = mode["height"], mode["width"]
    raster = np.full(shape, 30, dtype=np.uint8)
    cv.fillConvexPoly(raster, np.rint(rim).astype(np.int32), 30 + contrast)
    payload = _payload(raster, mode)
    digest = sha256(payload).hexdigest()
    id_ = sha256(f"static-ball:{camera}".encode()).hexdigest()[:32]
    path = root / id_
    path.mkdir()
    manifest = {"schema": "openflight-continuous-v1", "id": id_, "mode": mode,
                "identity": {"opened": camera}, "source": "native_camera_diagnostic"}
    (path / "recording.json").write_text(json.dumps(manifest), encoding="utf-8")
    (path / "result.json").write_text(
        json.dumps({"state": "complete", "written": 1}), encoding="utf-8",
    )
    (path / "frames.bin").write_bytes(payload)
    (path / "frames.jsonl").write_text(json.dumps(
        {"index": 0, "offset": 0, "size": len(payload), "sha256": digest},
    ) + "\n", encoding="utf-8")
    middle = rim.mean(axis=0)
    return {
        "recording_id": id_, "index": 0, "frame_sha256": digest,
        "center_hint_xy_px": middle.tolist(),
        "radius_hint_px": float(np.linalg.norm(rim - middle, axis=1).mean()),
    }


def _static_ball_packet(directory, data, truth, *, contrast=155):
    point = np.array([3., 1., 350.])
    rotation, translation = truth
    primary = _stationary_ball_clip(directory, data["primary_optics_candidate_json"], point)
    secondary = _stationary_ball_clip(directory, data["secondary_optics_candidate_json"],
                                      rotation @ point + translation, contrast=contrast)
    return {
        "primary": primary, "secondary": secondary, "same_unmoved_ball_confirmed": True,
        "measured_ball_radius_mm": 21.35, "min_parallax_deg": 4.0,
        "max_ray_separation_mm": 2.0, "max_same_center_delta_mm": 10.0,
    }, point


@pytest.mark.parametrize("archives", (False, True), indirect=True)
def test_stationary_ball_route_checks_original_optical_rims_not_submitted_centers(archives, tmp_path):
    data, truth = archives
    packet, point = _static_ball_packet(tmp_path, data, truth)
    data["stationary_ball_check"] = packet
    before = {p: sha256(p.read_bytes()).digest() for p in tmp_path.glob("*/*")}
    client = server.app.test_client()
    reply = client.post(
        "/api/face-impact/camera-setup/static-camera-pair-review", json=data,
        headers={"X-OpenFlight-Camera-Setup": "1", "X-OpenFlight-Physical-Camera": "test-token"},
    )
    assert reply.status_code == 200, reply.json
    result = reply.json["stationary_ball_check"]
    assert np.linalg.norm(result["triangulated_center_in_primary_mm"] - point) < 3.
    assert result["source_hashes"] == [packet["primary"]["frame_sha256"], packet["secondary"]["frame_sha256"]]
    for side in ("primary", "secondary"):
        optics = json.loads(data[f"{side}_optics_candidate_json"])
        width, height = (optics["mode"][key] for key in ("width", "height"))
        payload = (tmp_path / packet[side]["recording_id"] / "frames.bin").read_bytes()
        assert result[f"{side}_source"]["original_luma_sha256"] == sha256(payload[:width * height]).hexdigest()
        source = result[f"{side}_source"]
        x0, y0, x1, y1 = source["original_ball_region_xyxy_px"]
        image = np.frombuffer(payload[:width * height], np.uint8).reshape(height, width)
        assert 0 < x0 < x1 < width and 0 < y0 < y1 < height
        assert source["original_ball_region_luma_sha256"] == sha256(image[y0:y1, x0:x1].tobytes()).hexdigest()
    assert min(result[key]["original_rim_samples"] for key in ("primary_source", "secondary_source")) >= 20
    assert not result["eligible_for_live_impact"]
    assert not result["physically_validated"]
    assert not result["exposure_sync_verified"]
    assert before == {p: sha256(p.read_bytes()).digest() for p in tmp_path.glob("*/*")}


@pytest.mark.parametrize("reason,contrast,pattern", [
    ("contrast", 6, "contrast"),
    ("hash", 155, "original payload hash"),
    ("pixels", 155, "SHA-256"),
    ("wrong-camera", 155, "same camera and native mode"),
    ("not-static", 155, "same ball stayed still"),
])
def test_bad_stationary_ball_evidence_does_not_yield_a_depth(archives, tmp_path, reason, contrast, pattern):
    data, truth = archives
    packet, _ = _static_ball_packet(tmp_path, data, truth, contrast=contrast)
    data["stationary_ball_check"] = packet
    second = packet["secondary"]
    if reason == "hash":
        second["frame_sha256"] = "0" * 64
    elif reason == "pixels":
        with (tmp_path / second["recording_id"] / "frames.bin").open("rb+") as payload:
            payload.write(b"x")
    elif reason == "wrong-camera":
        packet["secondary"] = packet["primary"]
    elif reason == "not-static":
        packet["same_unmoved_ball_confirmed"] = False
    with pytest.raises(ValueError, match=pattern):
        routes.recording_action("static-camera-pair-review", None, data, physical_authorized=True)


@pytest.mark.parametrize("archives", [False, True], indirect=True)
def test_static_board_hint_chooses_unused_verified_original_without_confirming_pair(archives, tmp_path):
    data, _ = archives
    before = {p: sha256(p.read_bytes()).digest() for p in tmp_path.glob("*/*")}
    client = server.app.test_client()
    endpoint = "/api/face-impact/camera-setup/static-camera-board-frame"
    local = {"X-OpenFlight-Camera-Setup": "1"}
    desktop = {**local, "X-OpenFlight-Physical-Camera": "test-token"}
    base = {"id": data["id"], "optics_candidate_json": data["primary_optics_candidate_json"]}
    assert client.post(endpoint, json=base, headers=local).status_code == 403
    first = client.post(endpoint, json=base, headers=desktop)
    assert first.status_code == 200 and first.headers["Cache-Control"] == "no-store"
    found = first.json
    assert found["status"] == "visible_board_hint_requires_review"
    assert found["requires_orientation_confirmation"] and not found["physically_validated"]
    assert "orientation_choice" not in found and "exposure_sync_verified" not in found
    assert found["recording_id"] == data["id"]
    known = [row["primary"] for row in data["fit_pairs"] + data["held_out_pairs"]]
    assert found["frame_sha256"] == known[found["index"]]["frame_sha256"]
    later = client.post(
        endpoint, json={**base, "exclude_frame_indexes": [found["index"]]}, headers=desktop,
    )
    assert later.status_code == 200 and later.json["index"] != found["index"]
    assert later.json["frame_sha256"] == known[later.json["index"]]["frame_sha256"]
    for change in ({"exclude_frame_indexes": [True]}, {"exclude_frame_indexes": list(range(5))},
                   {"optics_candidate_json": data["secondary_optics_candidate_json"]}):
        rejected = client.post(endpoint, json={**base, **change}, headers=desktop)
        assert rejected.status_code == 422
    assert {p: sha256(p.read_bytes()).digest() for p in tmp_path.glob("*/*")} == before


def test_static_board_hint_does_not_reuse_same_luma_with_changed_chroma(archives, tmp_path):
    from io import BytesIO

    from openflight.camera.continuous_recording import open_recording
    from openflight.camera.static_camera_recording_review import suggest_static_board_frame

    data, _ = archives
    path = tmp_path / data["id"]
    manifest = open_recording(path)
    rgb_luma = (path / "frames.bin").read_bytes()
    chunks = [rgb_luma[row["offset"]:row["offset"] + row["size"]] for row in manifest["frames"]]
    mode = {**manifest["mode"], "pixel_format": "NV12", "numerator": 60, "denominator": 1, "format": 2}
    optic = json.loads(data["primary_optics_candidate_json"])
    optic["mode"] = mode
    replay, rows = BytesIO(), []
    for index, luma in enumerate([chunks[0], chunks[0], chunks[1]]):
        raw = luma + bytes([128 + index]) * (len(luma) // 2)
        rows.append({"index": index, "sha256": sha256(raw).hexdigest(),
                     "offset": replay.tell(), "size": len(raw)})
        replay.write(raw)
    result = suggest_static_board_frame(replay, {**manifest, "mode": mode, "frames": rows}, {
        "id": data["id"], "optics_candidate_json": json.dumps(optic), "exclude_frame_indexes": [0],
    })
    assert result["index"] == 2 and result["frame_sha256"] == rows[2]["sha256"]


def test_static_board_catalogue_filters_saved_clips_without_reading_pixels(archives, tmp_path, monkeypatch):
    from shutil import copytree

    data, _ = archives
    source = tmp_path / data["id"]
    raw_optics = json.loads(data["primary_optics_candidate_json"])

    def extra(key, **overrides):
        path = tmp_path / (key * 32)
        copytree(source, path)
        manifest = json.loads((path / "recording.json").read_text())
        (path / "recording.json").write_text(json.dumps({**manifest, "id": path.name, **overrides}))
        return path

    training = extra("1", capture_purpose=None)
    other_mode = extra("2", mode={**raw_optics["mode"], "numerator": 120})
    partial = extra("3")
    (partial / "result.json").write_text('{"state":"partial","written":5}')
    calibration = extra("4")
    raw_optics["recording_id"] = calibration.name
    corrupt = extra("5")
    (corrupt / "recording.json").write_text("{")
    incomplete = extra("6")
    (incomplete / "frames.bin").unlink()
    second_match = extra("7")
    # Listing parses metadata/index and checks file extent, but cannot open a raw payload.
    from pathlib import Path

    original_open = Path.open

    def checked_open(path, *args, **kwargs):
        assert path.name != "frames.bin"
        return original_open(path, *args, **kwargs)

    assert training.exists() and other_mode.exists()
    monkeypatch.setattr(Path, "open", checked_open)
    client = server.app.test_client()
    endpoint = "/api/face-impact/camera-setup/static-camera-board-clips"
    local = {"X-OpenFlight-Camera-Setup": "1"}
    desktop = {**local, "X-OpenFlight-Physical-Camera": "test-token"}
    primary = {"optics_candidate_json": json.dumps(raw_optics)}
    assert client.post(endpoint, json=primary, headers=local).status_code == 403
    reply = client.post(endpoint, json=primary, headers=desktop)
    assert reply.status_code == 200 and reply.headers["Cache-Control"] == "no-store"
    assert reply.json == {"recordings": [second_match.name, source.name]}
    overhead = client.post(endpoint, json={
        "optics_candidate_json": data["secondary_optics_candidate_json"],
    }, headers=desktop)
    assert overhead.json == {"recordings": [data["secondary_id"]]}
    raw_optics["camera_identity"] = "unused-mode"
    assert client.post(endpoint, json={"optics_candidate_json": json.dumps(raw_optics)},
                       headers=desktop).json == {"recordings": []}
    assert client.post(endpoint, json={"optics_candidate_json": "{}"}, headers=desktop).status_code == 422


def test_static_board_hint_prefers_a_new_pose_to_a_brightened_repeat(archives, tmp_path):
    from io import BytesIO

    from openflight.camera.continuous_recording import open_recording
    from openflight.camera.static_camera_recording_review import suggest_static_board_frame

    data, _ = archives
    path = tmp_path / data["id"]
    manifest = open_recording(path)
    contents = (path / "frames.bin").read_bytes()
    chunks = [contents[row["offset"]:row["offset"] + row["size"]] for row in manifest["frames"]]
    # The same board corners are visible with a different intensity and original hash.
    repeated_pose = bytes(np.asarray(bytearray(chunks[0]), dtype=np.uint8) // 2 + 20)
    assert repeated_pose != chunks[0]
    replay, rows = BytesIO(), []
    for index, luma in enumerate((chunks[0], repeated_pose, chunks[1])):
        rows.append({"index": index, "sha256": sha256(luma).hexdigest(),
                     "offset": replay.tell(), "size": len(luma)})
        replay.write(luma)
    request = {
        "id": data["id"], "optics_candidate_json": data["primary_optics_candidate_json"], "exclude_frame_indexes": [0],
    }
    result = suggest_static_board_frame(replay, {**manifest, "frames": rows}, request)
    assert result["index"] == 2 and result["frame_sha256"] == rows[2]["sha256"]
    with pytest.raises(ValueError, match="different checkerboard pose"):
        suggest_static_board_frame(replay, {**manifest, "frames": rows[:2]}, request)


@pytest.mark.parametrize("archives", [True], indirect=True)
def test_static_fit_and_check_cannot_share_the_same_nv12_luminance(archives, tmp_path):
    from openflight.camera.continuous_recording import open_recording

    data, _ = archives
    for side, recording_id in (("primary", data["id"]), ("secondary", data["secondary_id"])):
        directory = tmp_path / recording_id
        manifest = open_recording(directory)
        rows = manifest["frames"]
        reference = data["fit_pairs"][0][side]
        held = data["held_out_pairs"][0][side]
        first, reused = rows[reference["index"]], rows[held["index"]]
        luma_bytes = manifest["mode"]["width"] * manifest["mode"]["height"]
        with (directory / "frames.bin").open("r+b") as stream:
            stream.seek(first["offset"])
            y = stream.read(luma_bytes)
            altered = y + bytes([129]) * (luma_bytes // 2)
            stream.seek(reused["offset"])
            stream.write(altered)
        reused["sha256"] = sha256(altered).hexdigest()
        assert reused["sha256"] != first["sha256"]
        held.update(frame_sha256=reused["sha256"],
                    orientation_choice=reference["orientation_choice"] ^ 3)
        (directory / "frames.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8",
        )
    client = server.app.test_client()
    result = client.post("/api/face-impact/camera-setup/static-camera-pair-review", json=data, headers={
        "X-OpenFlight-Camera-Setup": "1", "X-OpenFlight-Physical-Camera": "test-token",
    })
    assert result.status_code == 422, result.json
    assert "reused" in result.json["error"]


@pytest.mark.parametrize("archives", ("converging",), indirect=True)
@pytest.mark.parametrize("change_background", (False, True))
def test_static_ball_crosscheck_rejects_relabelled_identical_luminance(
    archives, tmp_path, change_background,
):
    data, truth = archives
    packet, _ = _static_ball_packet(tmp_path, data, truth)
    first, second = packet["primary"], packet["secondary"]
    primary = (tmp_path / first["recording_id"] / "frames.bin").read_bytes()
    secondary_path = tmp_path / second["recording_id"]
    size = 640 * 480
    luma = bytearray(primary[:size])
    if change_background:
        # Far from either chosen ball; does not change any sampled rim.
        luma[0] += 1
    secondary = bytes(luma) + bytes([130]) * (size // 2)
    second["frame_sha256"] = sha256(secondary).hexdigest()
    assert second["frame_sha256"] != first["frame_sha256"]
    (secondary_path / "frames.bin").write_bytes(secondary)
    (secondary_path / "frames.jsonl").write_text(json.dumps({
        "index": 0, "offset": 0, "size": len(secondary), "sha256": second["frame_sha256"],
    }) + "\n", encoding="utf-8")
    data["stationary_ball_check"] = packet
    client = server.app.test_client()
    reply = client.post(
        "/api/face-impact/camera-setup/static-camera-pair-review", json=data,
        headers={"X-OpenFlight-Camera-Setup": "1", "X-OpenFlight-Physical-Camera": "test-token"},
    )
    assert reply.status_code == 422, reply.json
    assert "identical stationary-ball luminance" in reply.json["error"]
