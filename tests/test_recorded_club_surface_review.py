"""Exact original frame authority plus independent physical fit/scale review."""

import json
from copy import deepcopy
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


def _evidence(curved, native=False):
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
    if native:
        mode.update(pixel_format="NV12", format=2, numerator=210, denominator=1)
    manifest = {"id": "test-clip", "state": "complete", "source": "synthetic_camera_setup_fixture",
                "identity": {"opened": "test-camera"}, "mode": mode, "frames": []}
    stream, annotations = BytesIO(), {"fit_views": [], "validation_views": []}
    for index, (rotation, translation) in enumerate(scene.POSES):
        lens = (np.array(rotation), np.array(translation, dtype=float), CAMERA.camera_matrix, CAMERA.distortion)
        pixels = cv.projectPoints(np.array(list(points.values())), *lens)[0].reshape(-1, 2)
        board = cv.projectPoints(BOARD.object_points(), *lens)[0].reshape(-1, 2)
        payload = bytes([index]) * (SIZE[0] * SIZE[1] * (3 if native else 2) // 2)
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

def _named_surface_fixture(textured=False, square_mm=None, marker_assoc=None):
    from openflight.camera.real_shot_marker_geometry_sidecar import build_review_only_marker_sidecar
    from openflight.camera.real_shot_multiview_calibration import fit_recording_multiview_markers

    stream, manifest, packet = _evidence(True, native=True)
    if textured:
        raw = bytearray(stream.getvalue())
        patch = np.random.default_rng(726).integers(30, 230, size=(21, 21), dtype=np.uint8)
        for index, (x, y, bright) in enumerate(((70, 50, 0), (76, 46, 15))):
            entry = manifest["frames"][index]
            start = entry["offset"]
            luma = np.frombuffer(raw, offset=start, count=SIZE[0] * SIZE[1], dtype=np.uint8)
            luma = luma.reshape(SIZE[1], SIZE[0])
            luma[y-10:y+11, x-10:x+11] = patch + bright
            entry["sha256"] = sha256(raw[start:start + entry["size"]]).hexdigest()
            packet["annotations"]["fit_views"][index]["frame_sha256"] = entry["sha256"]
        stream = BytesIO(raw)
    if square_mm is not None:
        original_optics = json.loads(packet["optics_candidate_json"])
        original_optics["board"]["square_size_mm"] = 15
        packet["optics_candidate_json"] = json.dumps(original_optics)
        packet["club_board_square_size_mm"] = square_mm
    marker_packet = deepcopy(packet)
    association = marker_assoc or list(FIT_IDS[:2] + FIT_IDS[-2:])
    for split in marker_packet["annotations"].values():
        for view in split:
            points = view["marker_pixels_px"]
            view["marker_pixels_px"] = {key: points[key] for key in association}
    marker = fit_recording_multiview_markers(stream, manifest, marker_packet)
    profile = {
        "club": "Synthetic driver", "camera_identity": manifest["identity"]["opened"],
        "mode": manifest["mode"], "calibration_json": packet["optics_candidate_json"],
        "reference_px": list(marker_packet["annotations"]["fit_views"][0]["marker_pixels_px"].values()),
    }
    sidecar = build_review_only_marker_sidecar(
        profile, player_id="named-player", club_id="test-driver", candidate_json=json.dumps(marker),
        marker_ids_by_reference_index=association,
    )
    packet["named_club_review"] = {
        "player_id": "named-player", "club_id": "test-driver", "profile": profile, "marker_review": sidecar,
        "confirmed_same_assembly": True,
    }
    return stream, manifest, packet, association


def test_named_club_face_comparison_requires_exact_profile_clip_and_ordered_board_evidence(
    monkeypatch, tmp_path,
):
    from openflight import server
    from openflight.camera import continuous_recording_routes as routes
    from openflight.camera.recorded_club_surface_review import suggest_named_club_face_views

    stream, manifest, packet, association = _named_surface_fixture()
    frozen = deepcopy(packet)
    compared = review_recorded_club_surface(stream, manifest, packet)["named_club_face_review"]
    assert compared["club_id"] == "test-driver"
    assert compared["shared_fit_indexes"] == [0, 1, 2, 3]
    assert compared["shared_check_indexes"] == [4, 5, 6]
    assert [row["marker_id"] for row in compared["anatomical_marker_positions"]] == association
    assert not compared["physically_validated"] and not compared["metric_impact_ready"]
    assert packet == frozen

    for key, changed in (("player_id", "guest"), ("club_id", "other"), ("player_id", "other")):
        denied = deepcopy(frozen)
        denied["named_club_review"][key] = changed
        with pytest.raises(ValueError, match="no longer matches"):
            review_recorded_club_surface(stream, manifest, denied)
    changed_optics = deepcopy(frozen)
    changed_optics["named_club_review"]["profile"]["calibration_json"] += " "
    with pytest.raises(ValueError, match="no longer matches"):
        review_recorded_club_surface(stream, manifest, changed_optics)
    changed_mode = deepcopy(frozen)
    changed_mode["named_club_review"]["profile"]["mode"]["numerator"] = 120
    with pytest.raises(ValueError, match="no longer matches"):
        review_recorded_club_surface(stream, manifest, changed_mode)
    wrong_clip = deepcopy(frozen)
    wrong_clip["named_club_review"]["marker_review"]["recording_id"] = "elsewhere"
    with pytest.raises(ValueError, match="original club clip"):
        review_recorded_club_surface(stream, manifest, wrong_clip)
    missing = deepcopy(frozen)
    del missing["named_club_review"]["marker_review"]["fit_images"][0]["ordered_board_pixels_sha256"]
    with pytest.raises(ValueError, match="Review the saved marker views again"):
        review_recorded_club_surface(stream, manifest, missing)
    reversed_board = deepcopy(frozen)
    for split in reversed_board["annotations"].values():
        for row in split:
            row["board_pixels_px"].reverse()
    with pytest.raises(ValueError, match="checkerboard orientation"):
        review_recorded_club_surface(stream, manifest, reversed_board)

    plan = suggest_named_club_face_views(stream, manifest, frozen)
    assert [row["index"] for row in plan["fit_views"]] == [0, 1, 2]
    assert [row["index"] for row in plan["validation_views"]] == [4, 5]
    for row in [*plan["fit_views"], *plan["validation_views"]]:
        assert set(row) == {"index", "frame_sha256"}
        assert row["frame_sha256"] == manifest["frames"][row["index"]]["sha256"]
    with pytest.raises(ValueError, match="original club clip"):
        suggest_named_club_face_views(stream, manifest, wrong_clip)
    with pytest.raises(ValueError, match="no longer matches"):
        suggest_named_club_face_views(stream, manifest, changed_mode)
    legacy = deepcopy(frozen)
    for row in legacy["named_club_review"]["marker_review"]["fit_images"]:
        del row["ordered_board_pixels_sha256"]
    with pytest.raises(ValueError, match="Review the marker views again"):
        suggest_named_club_face_views(stream, manifest, legacy)
    original = stream.getvalue()
    with pytest.raises(ValueError, match="SHA-256"):
        suggest_named_club_face_views(BytesIO(b"X" + original[1:]), manifest, frozen)
    path = "/api/face-impact/camera-setup/multiview-suggest-views"
    (tmp_path / "frames.bin").write_bytes(original)
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(routes, "_select", lambda _, __: tmp_path)
    monkeypatch.setattr(routes, "_load_index", lambda _: manifest)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "review-test-token")
    client = server.app.test_client()
    local = {"X-OpenFlight-Camera-Setup": "1"}
    assert client.post(path, headers=local, json=frozen).status_code == 403
    response = client.post(path, headers={**local, "X-OpenFlight-Physical-Camera": "review-test-token"}, json=frozen)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert response.json == plan
    assert (tmp_path / "frames.bin").read_bytes() == original

def test_fit_proposal_route_verifies_source_roles_and_never_admits_observations(monkeypatch, tmp_path):
    from openflight import server
    from openflight.camera import continuous_recording_routes as routes

    stream, manifest, packet, _ = _named_surface_fixture(textured=True)
    original = stream.getvalue()
    (tmp_path / "frames.bin").write_bytes(original)
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(routes, "_select", lambda _, __: tmp_path)
    monkeypatch.setattr(routes, "_load_index", lambda _: manifest)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "review-test-token")
    client = server.app.test_client()
    path = "/api/face-impact/camera-setup/multiview-face-fit-proposal"
    local = {"X-OpenFlight-Camera-Setup": "1"}
    native = {**local, "X-OpenFlight-Physical-Camera": "review-test-token"}

    def frame(index):
        return {"index": index, "frame_sha256": manifest["frames"][index]["sha256"]}

    request = {
        "id": manifest["id"], "optics_candidate_json": packet["optics_candidate_json"],
        "named_club_review": packet["named_club_review"], "rigid_board_attachment_confirmed": True,
        "landmark_id": "surface-1", "observed_px": [70, 50], "confirmed_source_observation": True,
        "source": frame(0), "target": frame(1),
    }
    assert client.post(path, headers=local, json=request).status_code == 403
    response = client.post(path, headers=native, json=request)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert response.json["pixel_xy"] == [76, 46]
    assert response.json["target"] == frame(1)
    assert response.json["evidence_class"] == "suggested_correspondence_requires_review"
    assert not response.json["observation_saved"] and not response.json["physically_validated"]
    batch = {key: value for key, value in request.items() if key not in {"landmark_id", "observed_px"}}
    mixed = client.post(path, headers=native, json={
        **batch, "observed_points": {"surface-1": [70, 50], "surface-2": [100, 50]},
    })
    assert mixed.status_code == 200 and [row["pixel_xy"] for row in mixed.json["proposals"]] == [
        [76, 46], None,
    ]
    collided = client.post(path, headers=native, json={
        **batch, "observed_points": {"surface-1": [70, 50], "surface-2": [70, 50]},
    })
    assert collided.status_code == 200 and all(
        row["reason"] == "ambiguous_shared_patch" for row in collided.json["proposals"]
    )
    assert client.post(path, headers=native, json={
        **batch, "observed_points": {"surface-1": [70, 50], "check-1": [70, 50]},
    }).status_code == 422
    for key, value in (
        ("target", frame(4)),
        ("source", frame(5)),
        ("source", frame(1)),
        ("landmark_id", "check-1"),
        ("confirmed_source_observation", False),
        ("target", {**frame(1), "frame_sha256": "a" * 64}),
    ):
        assert client.post(path, headers=native, json={**request, key: value}).status_code == 422
    assert sorted(p.name for p in tmp_path.iterdir()) == ["frames.bin"]
    assert (tmp_path / "frames.bin").read_bytes() == original


def test_named_surface_uses_club_board_not_camera_optics_square_size():
    from openflight.camera.recorded_club_surface_review import suggest_named_club_face_views

    # Synthetic pixels were generated on 14 mm squares; declare only the
    # stored optics target as 15, with measured span at the actual club scale.
    stream, manifest, packet, _ = _named_surface_fixture(square_mm=14)
    frozen = deepcopy(packet)
    result = review_recorded_club_surface(stream, manifest, packet)
    assert result["club_board"]["square_size_mm"] == 14
    assert result["named_club_face_review"]["anatomical_marker_positions"]
    assert result["scale_check_error_mm"] < 1e-5
    assert result["metric_impact_ready"] is False and result["physically_validated"] is False
    assert packet == frozen
    del packet["club_board_square_size_mm"]
    extended = suggest_named_club_face_views(stream, manifest, {**packet, "include_board_receipts": True})
    assert extended["club_board"]["square_size_mm"] == 14
    assert all(len(row["ordered_board_pixels_sha256"]) == 64
               for row in extended["fit_views"] + extended["validation_views"])
    assert review_recorded_club_surface(stream, manifest, packet)["club_board"]["square_size_mm"] == 14
    packet["club_board_square_size_mm"] = 20
    with pytest.raises(ValueError, match="same club checkerboard scale"):
        review_recorded_club_surface(stream, manifest, packet)


def test_mixed_board_surface_can_prepare_live_after_explicit_confirmation():
    from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile

    stream, manifest, packet, markers = _named_surface_fixture(
        square_mm=14, marker_assoc=[FIT_IDS[i] for i in (0, 1, 4, 7)],
    )
    result = review_recorded_club_surface(stream, manifest, packet)
    hand = packet["face_handedness"]
    profile = packet["named_club_review"]["profile"]
    setup = {
        "schema": "openflight-live-metric-setup-v1",
        "face_handedness": hand,
        "face_reference": {
            "surface": "curved", "family": "driver", "model_id": "synthetic mixed board",
            "evidence_source": "synthetic surface review",
            "marker_xyz_mm": [
                row["xyz_face_mm"] for row in result["named_club_face_review"]["anatomical_marker_positions"]
            ],
            "face_outline_xy_mm": result["review_preview"]["outline_xy"],
            "bulge_radius_mm": result["bulge_radius_mm"], "roll_radius_mm": result["roll_radius_mm"],
        },
        "marker_ids_in_face_order": markers, "reference_marker_ids": markers,
        "marker_binding_source": "independent synthetic reference review",
        "reference_confirmed": True,
        "ball_radius_mm": 21.35, "ball_radius_source": "known synthetic sphere",
    }
    prepared = prepare_live_metric_profile(manifest, profile, setup)
    assert prepared.reference_fit_rms_px < 1e-4 and prepared.marker_ids == tuple(markers)
    assert prepared.face.width_mm == pytest.approx(80)
    assert prepared.face.bulge_radius_mm == pytest.approx(250)
    assert json.loads(profile["calibration_json"])["board"]["square_size_mm"] == 15
    with pytest.raises(ValueError, match="Confirm the visible reference identities"):
        prepare_live_metric_profile(manifest, profile, {**setup, "reference_confirmed": False})
