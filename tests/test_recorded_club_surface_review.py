"""Exact original frame authority plus independent physical fit/scale review."""

import json
from hashlib import sha256
from io import BytesIO

import numpy as np
import pytest
import test_real_shot_multiview_calibration as scene

from openflight.camera.recorded_club_surface_review import (
    CHECK_IDS,
    EDGE_IDS,
    FACE_AXIS_IDS,
    FIT_IDS,
    SCALE_IDS,
    SURFACE_REVIEW_LANDMARK_IDS,
    review_recorded_club_surface,
)

cv = pytest.importorskip("cv2")
SIZE, BOARD, CAMERA = scene.SIZE, scene.BOARD, scene.CAMERA


def _evidence(curved):
    origin = np.array([53.0, 49.0, -13.0])
    board_from_face, _ = cv.Rodrigues(np.array([np.pi - .18, -.09, .04]))

    def point(x, y):
        sag = np.sqrt(250**2 - x*x) - 250 + np.sqrt(180**2 - y*y) - 180 if curved else 0
        return origin + board_from_face @ [x, y, sag]

    points = dict(zip(FACE_AXIS_IDS, (point(0, 0), point(-28, 0), point(0, 12)), strict=True))
    for role, coords in (
        (FIT_IDS, [(x, y) for x in (-34, -12, 12, 34) for y in (-20, 20)]),
        (CHECK_IDS, [(-19, -11), (19, 9), (-22, 16), (22, -16)]),
        (EDGE_IDS, [(-40, -25), (40, -25), (40, 25), (-40, 25)]),
    ):
        points.update(zip(role, (point(x, y) for x, y in coords), strict=True))
    points.update(zip(SCALE_IDS, (np.array([10., 8., 0.]), np.array([45., 8., 0.])), strict=True))
    mode = {"width": SIZE[0], "height": SIZE[1], "pixel_format": "GRAY8"}
    manifest = {"id": "test-clip", "state": "complete", "source": "synthetic_camera_setup_fixture",
                "identity": {"opened": "test-camera"}, "mode": mode, "frames": []}
    stream, annotations = BytesIO(), {"fit_views": [], "validation_views": []}
    for index, (rotation, translation) in enumerate(scene.POSES):
        lens = (np.array(rotation), np.array(translation, dtype=float), CAMERA.camera_matrix, CAMERA.distortion)
        pixels = cv.projectPoints(np.array(list(points.values())), *lens)[0].reshape(-1, 2)
        board = cv.projectPoints(BOARD.object_points(), *lens)[0].reshape(-1, 2)
        payload = bytes([index]) * (SIZE[0] * SIZE[1])
        receipt = {"index": index, "sha256": sha256(payload).hexdigest(),
                   "offset": stream.tell(), "size": len(payload)}
        manifest["frames"].append(receipt)
        stream.write(payload)
        annotations["fit_views" if index < 4 else "validation_views"].append({
            "index": index, "frame_sha256": receipt["sha256"], "board_pixels_px": board.tolist(),
            "marker_pixels_px": dict(zip(points, pixels.tolist(), strict=True)),
        })
    candidate = {
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "recording_id": "separate-optics", "camera_identity": "test-camera", "mode": mode,
        "board": {"columns": BOARD.columns, "rows": BOARD.rows, "square_size_mm": BOARD.square_size_mm},
        "optics": {"camera_matrix": CAMERA.camera_matrix.tolist(), "distortion": CAMERA.distortion.tolist(),
                   "fit_rms_px": .01, "held_out_rms_px": [.01, .01, .01]},
    }
    return stream, manifest, {
        "id": manifest["id"], "optics_candidate_json": json.dumps(candidate), "strike_side_confirmed": True,
        "rigid_board_attachment_confirmed": True, "visible_face_landmarks_confirmed": True,
        "surface": "curved" if curved else "planar", "face_handedness": "right",
        "scale_check": {"measured_mm": 35, "confirmed_independent": True},
        "landmark_ids": list(SURFACE_REVIEW_LANDMARK_IDS), "annotations": annotations,
    }


@pytest.mark.parametrize("curved", [False, True])
def test_review_exact_scale_and_disjoint_physical_roles_from_original_camera_splits(curved):
    stream, manifest, packet = _evidence(curved)
    result = review_recorded_club_surface(stream, manifest, packet)
    assert result["scale_check_error_mm"] < 1e-6
    assert result["independent_surface_check_max_error_mm"] < 1e-5
    assert result["outline_review"]["heel_to_toe_chord_mm"] == pytest.approx(80)
    if curved:
        assert result["bulge_radius_mm"] == pytest.approx(250)
        assert result["roll_radius_mm"] == pytest.approx(180)
    else:
        assert result["bulge_radius_mm"] is None
    assert set(result["physical_fit_point_ids"]).isdisjoint(result["physical_check_point_ids"])
    assert {row["sha256"] for row in result["fit_images"]}.isdisjoint(
        row["sha256"] for row in result["validation_images"]
    )
    preview = result["review_preview"]
    np.testing.assert_allclose(preview["outline_xy"], [[40, -25], [-40, -25], [-40, 25], [40, 25]], atol=1e-4)
    np.testing.assert_allclose(preview["fit_xy"], [[-x, y] for x in (-34, -12, 12, 34) for y in (-20, 20)], atol=1e-4)
    np.testing.assert_allclose(preview["check_xy"], [[19, -11], [-19, 9], [22, 16], [-22, -16]], atol=1e-4)
    assert not result["metric_impact_ready"] and not result["physically_validated"]


def test_rejects_scale_error_unseen_edges_duplicated_views_and_wrong_mode():
    stream, manifest, packet = _evidence(False)
    with pytest.raises(ValueError, match="disagrees with checkerboard millimeters"):
        review_recorded_club_surface(stream, manifest, {
            **packet, "scale_check": {**packet["scale_check"], "measured_mm": 30},
        })
    with pytest.raises(ValueError, match="Choose planar or curved"):
        review_recorded_club_surface(stream, manifest, {**packet, "face_handedness": "unknown"})
    with pytest.raises(ValueError, match="same camera and native mode"):
        review_recorded_club_surface(stream, {**manifest, "identity": {"opened": "other"}}, packet)
    with pytest.raises(ValueError, match="different recorded frame payload"):
        review_recorded_club_surface(stream, manifest, {**packet, "annotations": {
            **packet["annotations"], "validation_views": packet["annotations"]["fit_views"][:2],
        }})
    for row in packet["annotations"]["validation_views"]:
        del row["marker_pixels_px"]["edge-4"]
    with pytest.raises(ValueError, match="edge-4.*two held-out"):
        review_recorded_club_surface(stream, manifest, packet)


def test_native_surface_route_checks_portable_authority_and_original_bytes(monkeypatch, tmp_path):
    from openflight import server
    from openflight.camera import continuous_recording_routes as routes

    stream, manifest, packet = _evidence(False)
    original = stream.getvalue()
    (tmp_path / "frames.bin").write_bytes(original)
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(routes, "_select", lambda _, __: tmp_path)
    monkeypatch.setattr(routes, "_load_index", lambda _: manifest)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "review-test-token")
    client = server.app.test_client()
    path = "/api/face-impact/camera-setup/multiview-face-surface"
    local = {"X-OpenFlight-Camera-Setup": "1"}
    assert client.post(path, headers=local, json=packet).status_code == 403
    result = client.post(path, headers={**local, "X-OpenFlight-Physical-Camera": "review-test-token"}, json=packet)
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert not result.json["metric_impact_ready"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["frames.bin"]
    assert (tmp_path / "frames.bin").read_bytes() == original


def test_rejects_relabelled_nearly_identical_physical_fit_and_check_locations():
    stream, manifest, packet = _evidence(False)
    for split in packet["annotations"].values():
        for view in split:
            x, y = view["marker_pixels_px"]["surface-1"]
            view["marker_pixels_px"]["check-1"] = [x + .2, y + .2]
    with pytest.raises(ValueError, match="separate physical"):
        review_recorded_club_surface(stream, manifest, packet)


def test_same_luminance_with_different_native_payload_does_not_make_independent_check_evidence():
    stream, manifest, packet = _evidence(False)
    old_frames = stream.getvalue()
    mode = {"width": SIZE[0], "height": SIZE[1], "pixel_format": "NV12",
            "numerator": 30, "denominator": 1, "format": 2}
    manifest["mode"] = mode
    optics = json.loads(packet["optics_candidate_json"])
    optics["mode"] = mode
    packet["optics_candidate_json"] = json.dumps(optics)
    new = BytesIO()
    for entry in manifest["frames"]:
        index = entry["index"]
        luminance = old_frames[entry["offset"]:entry["offset"] + entry["size"]]
        if index == 4:
            luminance = old_frames[:SIZE[0] * SIZE[1]]
        payload = luminance + bytes([128 + index]) * (SIZE[0] * SIZE[1] // 2)
        digest = sha256(payload).hexdigest()
        entry.update(offset=new.tell(), size=len(payload), sha256=digest)
        role, local_index = ("fit_views", index) if index < 4 else ("validation_views", index - 4)
        packet["annotations"][role][local_index]["frame_sha256"] = digest
        new.write(payload)
    with pytest.raises(ValueError, match="distinct luminance"):
        review_recorded_club_surface(new, manifest, packet)
