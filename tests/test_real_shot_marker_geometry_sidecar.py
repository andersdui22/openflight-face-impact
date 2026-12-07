"""Metadata binding tests; imported evidence remains separate and unverified."""

import json
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256

import pytest
import test_real_shot_multiview_calibration as fixture

from openflight.camera.real_shot_marker_geometry_sidecar import (
    build_review_only_marker_sidecar,
    marker_sidecar_matches_profile,
)


def _fixtures(count=5):
    _, fit, validation = fixture._case(count, depth=count == 5)
    geometry = fixture._solve(fit, validation)
    mode = {"width": fixture.SIZE[0], "height": fixture.SIZE[1], "pixel_format": "NV12",
            "format": 2, "numerator": 210, "denominator": 1}
    optics = json.dumps({
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "recording_id": "separate-optics-id", "camera_identity": "synthetic camera", "mode": mode,
        "board": asdict(fixture.BOARD),
        "optics": {
            "camera_matrix": fixture.CAMERA.camera_matrix.tolist(),
            "distortion": fixture.CAMERA.distortion.tolist(),
            "fit_rms_px": fixture.CAMERA.fit_rms_px,
            "held_out_rms_px": list(fixture.CAMERA.validation_rms_px),
        },
        "geometry": None,
    })
    profile = {
        "club": "7 iron" if count == 4 else "Driver", "camera_identity": "synthetic camera",
        "mode": mode, "calibration_json": optics,
        "reference_px": [list(map(float, pixel)) for pixel in fit[0].marker_pixels_px.values()],
    }

    def frames(views):
        return [
            {"index": int(v.view_id[1:]), "sha256": sha256(v.view_id.encode()).hexdigest()}
            for v in views
        ]

    candidate = {
        "schema": "openflight-real-shot-multiview-marker-candidate-v1",
        "recording_id": "different-club-recording", "camera_identity": profile["camera_identity"],
        "mode": deepcopy(mode), "optics_candidate_file_sha256": sha256(optics.encode()).hexdigest(),
        "fit_images": frames(fit), "validation_images": frames(validation),
        "geometry": asdict(geometry), "coordinate_system": "checkerboard_local_xyz_mm",
        "evidence_class": "candidate_from_operator_annotated_views",
        "face_origin_known": False, "face_surface_known": False,
        "metric_impact_ready": False, "physically_validated": False,
    }
    # The product uses actual numeric recording frame IDs, not V0, V1, ...
    for marker in candidate["geometry"]["marker_quality"]:
        for key in ("fit_view_ids", "held_out_view_ids"):
            marker[key] = [value[1:] for value in marker[key]]
    candidate["geometry"]["board_view_rms_px"] = [
        (key[1:], rms) for key, rms in geometry.board_view_rms_px
    ]
    return profile, candidate, list(geometry.marker_ids)


def _bind(profile, candidate, association):
    raw = json.dumps(candidate)
    return build_review_only_marker_sidecar(
        profile, player_id="player-1", club_id="my-7i", candidate_json=raw,
        marker_ids_by_reference_index=association,
    )


def _matches(sidecar, profile, *, player_id="player-1", club_id="my-7i"):
    return marker_sidecar_matches_profile(sidecar, profile, player_id=player_id, club_id=club_id)


@pytest.mark.parametrize("count", (4, 5))
def test_exact_attachment_keeps_legacy_candidate_unchanged_and_preserves_selected_order(count):
    profile, candidate, ids = _fixtures(count)
    raw_before = profile["calibration_json"]
    result = _bind(profile, candidate, ids[::-1])
    assert profile["calibration_json"] == raw_before
    assert "marker_geometry_candidate" not in profile
    assert _matches(result, profile)
    assert result["optics_file_sha256"] == sha256(raw_before.encode()).hexdigest()
    assert result["candidate_file_sha256"] == sha256(json.dumps(candidate).encode()).hexdigest()
    assert [marker["marker_id"] for marker in result["markers_by_reference_index"]] == ids[::-1]
    assert result["coordinate_system"] == "checkerboard_local_xyz_mm"
    assert result["association_source"] == "operator_selected_reference_pixel_order"
    assert not result["metric_impact_ready"]
    assert not result["tracking_geometry_ready"]
    assert not result["physically_validated"]
    assert not _matches(result, profile, club_id="other")
    assert not _matches(result, profile, player_id="other")


def test_ordered_reference_edit_or_even_equivalent_optics_reformat_invalidates_attachment():
    profile, candidate, ids = _fixtures()
    result = _bind(profile, candidate, ids)
    edited = deepcopy(profile)
    edited["reference_px"][:2] = edited["reference_px"][:2][::-1]
    assert not _matches(result, edited)
    reformatted = {**profile, "calibration_json": json.dumps(json.loads(profile["calibration_json"]), indent=2)}
    assert not _matches(result, reformatted)
    with pytest.raises(ValueError, match="attached optics file bytes"):
        _bind(reformatted, candidate, ids)


@pytest.mark.parametrize(("damage", "error"), [
    ("camera", "same camera"),
    ("native-rate", "exact native mode"),
    ("face-metric", "impact readiness"),
    ("duplicate-hash", "payload hashes must be disjoint"),
    ("duplicate-index", "indexes and payload hashes must be disjoint"),
    ("wrong-split", "declared fit and held-out split"),
    ("too-few-view-ids", "declared fit and held-out split"),
    ("bad-assignment", "exactly once"),
    ("suspicious-score", "checked limits"),
    ("bad-board-proof", "pose evidence is inconsistent"),
])
def test_ineligible_detached_candidate_cannot_replace_existing_profile(damage, error):
    profile, candidate, ids = _fixtures()
    frozen = deepcopy(profile)
    if damage == "camera":
        candidate["camera_identity"] = "different camera"
    elif damage == "native-rate":
        candidate["mode"]["numerator"] = 209
    elif damage == "face-metric":
        candidate["face_surface_known"] = True
    elif damage == "duplicate-hash":
        candidate["validation_images"][0]["sha256"] = candidate["fit_images"][0]["sha256"]
    elif damage == "duplicate-index":
        candidate["validation_images"][0]["index"] = candidate["fit_images"][0]["index"]
    elif damage == "wrong-split":
        index = candidate["fit_images"][0]["index"]
        candidate["geometry"]["marker_quality"][0]["held_out_view_ids"][0] = str(index)
    elif damage == "too-few-view-ids":
        candidate["geometry"]["marker_quality"][0]["held_out_view_ids"] = ["4"]
    elif damage == "bad-assignment":
        ids[0] = ids[-1]
    elif damage == "suspicious-score":
        candidate["geometry"]["marker_quality"][0]["held_out_max_error_px"] = 2.1
    elif damage == "bad-board-proof":
        key, _ = candidate["geometry"]["board_view_rms_px"][0]
        candidate["geometry"]["board_view_rms_px"][0] = (key, 1.1)
    with pytest.raises(ValueError, match=error):
        _bind(profile, candidate, ids)
    assert profile == frozen


def _request(monkeypatch):
    from openflight import server

    profile, candidate, ids = _fixtures()
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "dummy-desktop-token")
    # Review is detached: it should not block behind a live acquisition owner.
    monkeypatch.setattr(server, "camera_capture_runtime", object())
    payload = {
        "player_id": "player-1", "club_id": "my-7i", "profile": profile,
        "candidate_json": json.dumps(candidate), "marker_ids_by_reference_index": ids,
    }
    return server.app.test_client(), payload


def test_protected_setup_review_and_status_do_not_touch_camera_or_profile(monkeypatch):
    client, payload = _request(monkeypatch)
    route = "/api/face-impact/camera-setup/club-marker-geometry-review"
    local = {"X-OpenFlight-Camera-Setup": "1"}
    desktop = {**local, "X-OpenFlight-Physical-Camera": "dummy-desktop-token"}
    assert client.post(route, json=payload).status_code == 403
    assert client.post(route, json=payload, headers=local).status_code == 403
    assert client.post(route, json=payload, headers={**desktop, "Origin": "https://example.org"}).status_code == 403
    original_optics = payload["profile"]["calibration_json"]
    response = client.post(route, json=payload, headers=desktop)
    assert response.status_code == 200, response.json
    sidecar = response.json["sidecar"]
    assert not sidecar["tracking_geometry_ready"]
    assert not sidecar["metric_impact_ready"]
    assert len(sidecar["markers_by_reference_index"]) == 5
    assert sidecar["optics_file_sha256"] == sha256(original_optics.encode()).hexdigest()
    review = {key: payload[key] for key in ("profile", "player_id", "club_id")}
    review["sidecar"] = sidecar
    status_route = route + "-status"
    assert client.post(status_route, json=review, headers=local).status_code == 403
    assert client.post(status_route, json=review, headers=desktop).json == {"matches_profile": True}
    corrupt = deepcopy(review)
    corrupt["sidecar"]["markers_by_reference_index"][0]["xyz_board_mm"] = None
    assert client.post(status_route, json=corrupt, headers=desktop).json == {"matches_profile": False}
    review["profile"] = {**review["profile"], "reference_px": review["profile"]["reference_px"][::-1]}
    assert client.post(status_route, json=review, headers=desktop).json == {"matches_profile": False}
    assert payload["profile"]["calibration_json"] == original_optics


def test_protected_review_returns_validation_error_for_wrong_optics_or_mutated_mode(monkeypatch):
    client, payload = _request(monkeypatch)
    route = "/api/face-impact/camera-setup/club-marker-geometry-review"
    headers = {"X-OpenFlight-Camera-Setup": "1", "X-OpenFlight-Physical-Camera": "dummy-desktop-token"}
    data = deepcopy(payload)
    data["profile"]["calibration_json"] += " "
    assert client.post(route, json=data, headers=headers).status_code == 422
    data = deepcopy(payload)
    data["profile"]["mode"]["denominator"] = True
    response = client.post(route, json=data, headers=headers)
    assert response.status_code == 422
    assert "Invalid native mode denominator" in response.json["error"]


def test_different_recording_board_scale_stays_with_review_and_cannot_activate_live():
    profile, candidate, ids = _fixtures()
    candidate["club_board"] = {**asdict(fixture.BOARD), "square_size_mm": 20.0}
    assert fixture.BOARD.square_size_mm != 20.0
    review = _bind(profile, candidate, ids)
    assert review["club_board"] == candidate["club_board"]
    assert _matches(review, profile)
    assert not review["metric_impact_ready"] and not review["tracking_geometry_ready"]
    tampered = deepcopy(review)
    tampered["club_board"]["rows"] += 1
    assert not _matches(tampered, profile)
    candidate["club_board"] = asdict(fixture.BOARD)
    assert _matches(_bind(profile, candidate, ids), profile)
