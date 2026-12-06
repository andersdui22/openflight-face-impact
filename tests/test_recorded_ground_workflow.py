"""Recompute a ground review through the protected route and original stored bytes."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from json import dumps
from pathlib import Path

import cv2 as cv
import numpy as np
import pytest
from test_checkerboard_calibration import DISTORTION, MATRIX, SIZE
from test_club_mesh_landmark_registration import FACTOR, ROTATION as SCAN_ROTATION, TRANSLATION
from test_club_studio_registration_review import _payload as studio_registration_input
from test_real_shot_live_metric_profile import _setup
from test_real_shot_pose_3d import ROTATION
from test_recorded_ground_board_plane import original as original  # noqa: F401

from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile
from openflight.camera.recorded_ground_address_ball import (
    GroundBallReviewInputs,
    review_recorded_ground_address_ball,
)
from openflight.camera.recorded_ground_board_plane import review_recorded_ground_board_plane

_BOARD_ID = "b" * 32
_ADDRESS_ID = "c" * 32
_STRIKE_ID = "d" * 32
_FRAME = "generated face frame"


def _pack(raster):
    return raster.tobytes() + bytes([128]) * (raster.size // 2)


def _record(root, recording_id, mode, identity, payloads, *, native=False):
    path = root / recording_id
    path.mkdir(parents=True)
    records, offset = [], 0
    for i, payload in enumerate(payloads):
        records.append({
            "index": i, "offset": offset, "size": len(payload),
            "sha256": sha256(payload).hexdigest(),
            "driver_sample": {"delivery_sequence": i + 1, "discontinuity": False},
        })
        offset += len(payload)
    meta = {
        "schema": "openflight-continuous-v1", "id": recording_id, "mode": mode,
        "identity": identity,
        "source": "native_camera_diagnostic" if native else "synthetic_camera_setup_fixture",
    }
    (path / "recording.json").write_text(dumps(meta), encoding="utf-8")
    (path / "frames.bin").write_bytes(b"".join(payloads))
    (path / "frames.jsonl").write_text(
        "".join(dumps(row) + "\n" for row in records), encoding="utf-8"
    )
    (path / "result.json").write_text(
        dumps({"state": "complete", "written": len(records)}), encoding="utf-8"
    )
    return {**meta, "state": "complete", "frames": records}


@pytest.fixture
def case(original, tmp_path, monkeypatch):
    from openflight import server

    raw, board_manifest, board_request, *_ = original
    archive = tmp_path / "session.sqlite3"
    root = archive.with_suffix(".recordings")
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", archive)
    mode, identity = (board_manifest[key] for key in ("mode", "identity"))
    board = _record(root, _BOARD_ID, mode, identity, [raw])
    board_request = {**board_request, "index": 0}
    plane = review_recorded_ground_board_plane(BytesIO(raw), board, board_request)
    optics = board_request.pop("optics_candidate_json")
    needed = 21.3
    x, y = map(int, MATRIX[:2, 2])
    address_payloads = []
    for value in (155, 159, 163):
        raster = np.full(SIZE[::-1], 28, np.uint8)
        cv.circle(raster, (x, y), 37, value, -1)  # pylint: disable=no-member
        address_payloads.append(_pack(raster))
    address = _record(root, _ADDRESS_ID, mode, identity, address_payloads)
    address_input = {
        "frame_indexes": [0, 1, 2], "frame_sha256": [row["sha256"] for row in address["frames"]],
        "center_hint_xy_px": [x, y], "stationary_radius_hint_px": 37,
        "measured_ball_radius_mm": needed, "max_center_disagreement_mm": 4,
        "max_plane_penetration_mm": 2, "near_ball_mm": 1,
        "stationary_ball_confirmed": True, "unchanged_fixed_camera_confirmed": True,
    }
    ball = review_recorded_ground_address_ball(
        BytesIO(b"".join(address_payloads)), address, plane,
        GroundBallReviewInputs(**{
            key: tuple(value) if isinstance(value, list) else value
            for key, value in address_input.items()
        }, optics_candidate_json=optics),
    )

    _, club, setup = _setup()
    club.update(mode=mode, camera_identity=identity["opened"], calibration_json=optics)
    names = setup["reference_marker_ids"]
    landmarks = dict(zip(
        setup["marker_ids_in_face_order"], setup["face_reference"]["marker_xy_mm"], strict=True
    ))
    points = np.array([(*landmarks[name], 0) for name in names], dtype=float)
    sole = np.array([[0, -8, 0], [1, 3, 5], [12, 1, 7]], dtype=float)
    ref = ball.reference
    normal, target = ref.outward_normal, ref.target_forward
    center = ref.stationary_ball_center_mm
    projection = center - normal * ((center - ref.plane_origin_mm) @ normal)
    sole_camera = sole @ ROTATION.T
    extreme = sole_camera[np.argmin(sole_camera @ normal)]
    rotation = cv.Rodrigues(ROTATION)[0]  # pylint: disable=no-member
    annotations, strike_payloads = [], []
    for i, (offset, clearance) in enumerate(((-15, 5), (-5, -5), (5, -10), (15, 10))):
        translation = projection + target * offset + normal * clearance - extreme
        image_pts = cv.projectPoints(  # pylint: disable=no-member
            points, rotation, translation, MATRIX, DISTORTION
        )[0].reshape(-1, 2).tolist()
        if i == 0:
            club["reference_px"] = image_pts
        raster = np.full(SIZE[::-1], 28 + i, np.uint8)
        for pixel in image_pts:
            cv.circle(raster, tuple(np.rint(pixel).astype(int)), 2, 240, -1)  # pylint: disable=no-member
        payload = _pack(raster)
        strike_payloads.append(payload)
        annotations.append({
            "origin": {
                "recording_id": _STRIKE_ID, "frame_index": i, "delivery_sequence": i + 1,
                "payload_sha256": sha256(payload).hexdigest(),
                "luminance_sha256": sha256(raster.tobytes()).hexdigest(), "duplicate_of_index": None,
            },
            "markers": [
                {"identity": name, "xy_px": pixel, "evidence": "observed"}
                for name, pixel in zip(names, image_pts, strict=True)
            ],
        })
    strike = _record(root, _STRIKE_ID, mode, identity, strike_payloads)
    measured = [{"point_id": str(i), "xyz_face_mm": coords.tolist()} for i, coords in enumerate(sole)]
    profile = prepare_live_metric_profile(strike, club, setup)
    request = {
        "id": _STRIKE_ID, "board": {"id": _BOARD_ID, **board_request},
        "address": {"id": _ADDRESS_ID, **address_input}, "strike_window": [0, 3],
        "club_profile": club, "metric_setup": setup, "annotations": annotations,
        "marker_measurement_frame_id": _FRAME,
        "expected_club_calibration_revision": profile.revision,
        "fixed_camera_and_club_geometry_confirmed": True,
        "sole": {
            "primary": measured, "independent_repeat": measured,
            "protocol": {
                "measurement_frame_id": _FRAME, "primary_evidence_id": "initial synthetic set",
                "repeat_evidence_id": "repeat synthetic set", "max_point_disagreement_mm": .1,
                "contact_region_confirmed": True,
            },
        },
    }
    return server.app.test_client(), request, root, archive


def _post(client, request):
    return client.post("/api/face-impact/camera-setup/continuous-ground-replay-review",
                       json=request, headers={"X-OpenFlight-Camera-Setup": "1"})


def test_ground_replay_recomputes_each_reference_from_local_recordings(case):
    client, request, root, archive = case
    original_files = {file: file.read_bytes() for file in root.glob("*/*")}
    response = _post(client, request)
    assert response.status_code == 200, response.json
    assert response.headers["Cache-Control"] == "no-store"
    output = response.json
    assert output["schema"] == "openflight-ground-replay-review-v1"
    assert output["archived"] is output["physically_validated"] is False
    result = output["result"]
    assert result["sensor_timing_verified"] is False
    assert result["analysis"]["first_contact"]["ball_relative_mm"] == pytest.approx(-10, abs=.1)
    assert result["analysis"]["low_point"]["ball_relative_mm"] == pytest.approx(5, abs=.1)
    samples = result["analysis"]["clearance_samples"]
    assert [row["frame_index"] for row in samples] == [0, 1, 2, 3]
    assert [row["clearance_mm"] for row in samples] == pytest.approx([5, -5, -10, 10], abs=.1)
    assert [row["ball_relative_min_mm"] for row in samples] == pytest.approx([-15, -5, 5, 15], abs=.1)
    assert output["address_recording_id"] == _ADDRESS_ID
    assert output["ground_board_recording_id"] == _BOARD_ID
    assert not archive.exists()
    assert {file: file.read_bytes() for file in root.glob("*/*")} == original_files


def test_replay_does_not_accept_preapproved_geometry_or_other_recording_sources(case):
    client, request, root, archive = case
    for role, key, value in (
        ("board", "plane", [0, 1, 0]),
        ("address", "frame_sha256", ["b" * 64] * 3),
        ("board", "id", "../not-an-id"),
    ):
        edit = deepcopy(request)
        edit[role][key] = value
        assert _post(client, edit).status_code == 422
    address_meta = Path(root / _ADDRESS_ID / "recording.json")
    import json
    manifest = json.loads(address_meta.read_text())
    manifest["source"] = "native_camera_diagnostic"
    address_meta.write_text(dumps(manifest))
    from openflight.camera.continuous_recording_routes import _load_index
    _load_index.cache_clear()
    assert _post(client, request).status_code == 403
    assert not archive.exists()


def test_replay_preserves_a_withheld_outcome_for_weak_marker_evidence(case):
    client, request, _, archive = case
    request["annotations"][1]["markers"][0]["evidence"] = "weak_observed"
    response = _post(client, request)
    assert response.status_code == 200
    output = response.json["result"]
    assert output["pose_frames"][1]["status"] == "less_than_four_strong_observations"
    assert output["analysis"]["clearance_samples"] == []
    for key in ("first_contact", "low_point"):
        observation = output["analysis"][key]
        assert observation["status"] == "withheld"
        assert observation["ball_relative_mm"] is None
    assert not archive.exists()


def _post_address(client, request):
    return client.post(
        "/api/face-impact/camera-setup/continuous-ground-address-review",
        json=request, headers={"X-OpenFlight-Camera-Setup": "1"},
    )


def test_standalone_address_requires_board_and_three_original_frames_without_saving(case):
    client, replay, root, archive = case
    request = {
        "board": replay["board"], "address": replay["address"],
        "optics_candidate_json": replay["club_profile"]["calibration_json"],
    }
    source_bytes = {file: file.read_bytes() for file in root.glob("*/*")}
    response = _post_address(client, request)
    assert response.status_code == 200, response.json
    assert response.headers["Cache-Control"] == "no-store"
    output = response.json
    assert output["schema"] == "openflight-ground-stationary-address-review-v1"
    assert output["archived"] is output["physically_validated"] is False
    assert output["recording_id"] == _ADDRESS_ID and output["board_recording_id"] == _BOARD_ID
    assert output["frame_indexes"] == [0, 1, 2]
    assert output["frame_sha256"] == request["address"]["frame_sha256"]
    assert output["board_frame_sha256"] == request["board"]["frame_sha256"]
    assert output["center_disagreement_mm"] < 4
    assert "reference" not in output and "result" not in output
    assert not archive.exists()
    assert {file: file.read_bytes() for file in root.glob("*/*")} == source_bytes


@pytest.mark.parametrize(("section", "key", "value"), [
    ("board", "frame_sha256", "0" * 64),
    ("board", "prefitted_plane", {}),
    ("address", "frame_indexes", [0, 1, 1]),
    ("address", "unchanged_fixed_camera_confirmed", False),
    ("address", "center_hint_xy_px", [8, 8]),
])
def test_standalone_address_rejects_unsupported_source_or_unconfirmed_input(case, section, key, value):
    client, replay, _, archive = case
    request = {
        "board": replay["board"], "address": replay["address"],
        "optics_candidate_json": replay["club_profile"]["calibration_json"],
    }
    request[section][key] = value
    response = _post_address(client, request)
    assert response.status_code == 422, response.json
    assert not archive.exists()


def test_measured_sole_calibration_preview_returns_only_repeat_evidence(case):
    client, replay, _, archive = case
    route = "/api/face-impact/camera-setup/ground-measured-sole-review"
    headers = {"X-OpenFlight-Camera-Setup": "1"}
    sole = replay["sole"]
    response = client.post(route, json=sole, headers=headers)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    output = response.json
    assert output["schema"] == "openflight-ground-measured-sole-review-v1"
    assert output["measurement_frame_id"] == _FRAME
    assert output["point_ids"] == ["0", "1", "2"]
    assert output["repeat_max_mm"] == pytest.approx(0)
    assert output["physically_validated"] is output["archived"] is False
    assert "vertices_face_mm" not in output
    sole["protocol"]["repeat_evidence_id"] = sole["protocol"]["primary_evidence_id"]
    rejected = client.post(route, json=sole, headers=headers)
    assert rejected.status_code == 422 and "separately identified" in rejected.json["error"]
    assert not archive.exists()


def test_guided_strike_uses_exact_frame_receipts_and_same_calibration(case):
    client, replay, _, archive = case
    route = "/api/face-impact/camera-setup/continuous-ground-strike-inputs"
    headers = {"X-OpenFlight-Camera-Setup": "1"}
    request = {key: replay[key] for key in ("id", "strike_window", "club_profile", "metric_setup")}
    response = client.post(route, json=request, headers=headers)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    output = response.json
    assert output["schema"] == "openflight-ground-strike-inputs-v1"
    assert output["archived"] is output["physically_validated"] is output["sensor_timing_verified"] is False
    assert output["calibration_revision"] == replay["expected_club_calibration_revision"]
    assert output["origins"] == [row["origin"] for row in replay["annotations"]]
    assert output["marker_ids"] == request["metric_setup"]["reference_marker_ids"]
    assert "observations" not in output
    assert client.post(route, json={**request, "strike_window": [True, 2]}, headers=headers).status_code == 422
    assert client.post(route, json={**request, "id": _BOARD_ID}, headers=headers).status_code == 422
    wrong_club = {**request["club_profile"], "camera_identity": "another camera"}
    mismatch = client.post(route, json={**request, "club_profile": wrong_club}, headers=headers)
    assert mismatch.status_code == 422 and "same camera" in mismatch.json["error"]
    assert not archive.exists()

def test_ground_replay_recomputes_optional_exact_registered_mesh_sole(case, monkeypatch):
    client, replay, _, archive = case
    route = "/api/face-impact/camera-setup/continuous-ground-mesh-replay-review?format=obj"
    headers = {"X-OpenFlight-Camera-Setup": "1"}
    raw_sole = np.asarray([row["xyz_face_mm"] for row in replay["sole"]["primary"]])
    original = (raw_sole - TRANSLATION) @ SCAN_ROTATION / FACTOR
    raw = ("\n".join(["v " + " ".join(map(str, row)) for row in original] + ["f 1 2 3"]) + "\n").encode()
    registration = studio_registration_input()
    registration["mesh_sha256"] = registration["scale"]["mesh_sha256"] = sha256(raw).hexdigest()
    registration["evidence"]["measurement_frame_id"] = _FRAME
    replay["sole"] = {
        "registration": registration, "triangle_indexes": [0],
        "measurement_frame_id": _FRAME, "sole_patch_confirmed": True,
    }

    def post(data, payload=raw):
        return client.post(route, data={"mesh": (BytesIO(payload), "club.obj"), "evidence": dumps(data)},
                           headers=headers)

    response = post(replay)
    assert response.status_code == 200, response.json
    result = response.json
    assert result["sole_mesh_sha256"] == sha256(raw).hexdigest()
    assert result["sole_measurement_evidence_ids"] is None
    assert result["result"]["analysis"]["first_contact"]["ball_relative_mm"] == pytest.approx(-10, abs=.1)
    assert result["result"]["analysis"]["low_point"]["ball_relative_mm"] == pytest.approx(5, abs=.1)
    assert result["archived"] is result["physically_validated"] is False
    assert post(replay, raw + b"# different source\n").status_code == 422
    wrong_frame = {**replay, "marker_measurement_frame_id": "unmatched physical frame"}
    assert post(wrong_frame).status_code == 422

    from openflight.camera import recorded_ground_workflow

    def unexpected_review(*_args):
        pytest.fail("A known scan/club axis mismatch must not start optical board/ball reconstruction")

    monkeypatch.setattr(recorded_ground_workflow, "_review_board_and_address", unexpected_review)
    mismatch = post({**replay, "metric_setup": {**replay["metric_setup"], "face_handedness": "right"}})
    assert mismatch.status_code == 422
    assert "same measured handedness frame" in mismatch.json["error"]
    assert not archive.exists()


def _with_departure_fixture(case, pose_indexes, centers):
    client, data, root, _ = case
    old_frames = (root / _STRIKE_ID / "frames.bin").read_bytes()
    frame_bytes = SIZE[0] * SIZE[1] * 3 // 2
    new_id = "e" * 32
    meta = data["club_profile"]
    payloads, rows = [], []
    for i, (pose, center) in enumerate(zip(pose_indexes, centers, strict=True)):
        source = old_frames[pose * frame_bytes:(pose + 1) * frame_bytes]
        raster = np.frombuffer(source, dtype=np.uint8, count=SIZE[0] * SIZE[1]).reshape(SIZE[::-1]).copy()
        raster[0, 0] = 50 + i
        if center is not None:
            cv.circle(raster, center, 18, 194, -1)  # pylint: disable=no-member
        payload = _pack(raster)
        payloads.append(payload)
        annotation = deepcopy(data["annotations"][pose])
        annotation["origin"].update(
            recording_id=new_id, frame_index=i, delivery_sequence=i+1,
            payload_sha256=sha256(payload).hexdigest(),
            luminance_sha256=sha256(raster.tobytes()).hexdigest(),
        )
        rows.append(annotation)
    _record(root, new_id, meta["mode"], {"opened": meta["camera_identity"]}, payloads)
    return client, {**data, "id": new_id, "strike_window": [0, len(rows)-1], "annotations": rows}


@pytest.mark.parametrize(("poses", "departure", "order", "reason"), [
    ((0, 1, 2, 3, 3, 3, 3), True, "modeled_crossing_before_departure", None),
    ((0, 0, 0, 0, 1, 2, 3), True, "inconclusive", "event_intervals_overlap_or_touch"),
    ((0, 1, 2, 3, 3, 3, 3), False, "inconclusive", "need_bound_observed_ball_departure"),
])
def test_ground_replay_binds_departure_independently_to_original_window(case, poses, departure, order, reason):
    centers = [(140, 180)] * 4 + ([(173, 180), (206, 180), (239, 180)] if departure else [None] * 3)
    client, data = _with_departure_fixture(case, poses, centers)
    response = _post(client, data)
    assert response.status_code == 200, response.json
    info = response.json["result"]["departure_order"]
    assert info == {
        "order": order, "reason": reason, "physically_validated": False, "sensor_timing_verified": False,
    }


def test_mat_check_is_optional_and_never_replaces_the_reviewed_optical_ball(case):
    client, replay, root, archive = case
    request = {
        "board": replay["board"], "address": replay["address"],
        "optics_candidate_json": replay["club_profile"]["calibration_json"],
    }
    source_bytes = {file: file.read_bytes() for file in root.glob("*/*")}
    ordinary = _post_address(client, request)
    assert ordinary.status_code == 200 and "mat_support_review" not in ordinary.json
    request["mat_support_check"] = {
        "resting_on_reviewed_mat": True, "max_disagreement_mm": .001,
    }
    result = _post_address(client, request)
    assert result.status_code == 200, result.json
    optical = result.json
    comparison = optical.pop("mat_support_review")
    assert optical == ordinary.json
    assert comparison["status"] == "withheld"
    assert comparison["physically_validated"] is False
    assert "mat_constrained_center_mm" not in comparison
    assert not archive.exists()
    assert {file: file.read_bytes() for file in root.glob("*/*")} == source_bytes


@pytest.mark.parametrize("confirmation,limit", [(False, 3), (1, 3), (True, 0), (True, True)])
def test_requested_mat_check_requires_explicit_resting_confirmation_and_positive_limit(case, confirmation, limit):
    client, replay, _, archive = case
    request = {
        "board": replay["board"], "address": replay["address"],
        "optics_candidate_json": replay["club_profile"]["calibration_json"],
        "mat_support_check": {"resting_on_reviewed_mat": confirmation, "max_disagreement_mm": limit},
    }
    assert _post_address(client, request).status_code == 422
    assert not archive.exists()
