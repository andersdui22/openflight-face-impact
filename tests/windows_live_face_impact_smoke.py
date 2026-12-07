"""Packaged Windows live-training/diagnostic flow through the synthetic USB adapter."""

import argparse
import io
import json
import os
import socket
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile


def _wait(read, accept, message):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        try:
            value = read()
            if accept(value):
                return value
        except (URLError, TimeoutError):
            pass
        time.sleep(0.06)
    raise RuntimeError(message)


def _requests(origin, token="synthetic-training-authorization"):
    def get(path):
        with urlopen(origin + path, timeout=5) as response:
            return response.read()

    def post(path, value):
        headers = {"Content-Type": "application/json", "X-OpenFlight-Smoke": "usb-fixture",
                   "X-OpenFlight-Camera-Setup": "1", "X-OpenFlight-Physical-Camera": token}
        request = Request(origin + path, data=json.dumps(value).encode(), headers=headers)
        with urlopen(request, timeout=5) as response:
            return json.load(response)
    return get, post


def _check_archive(raw, run):
    with ZipFile(io.BytesIO(raw)) as archive:
        assert archive.testzip() is None
        info = json.loads(archive.read("manifest.json"))
        assert info["run_id"] == run and info["candidate_recordings"] == 2, info
        assert info["saved_shots"] == 2 and info["saved_shot_original_clips"] == 0, info
        rows = [json.loads(line) for line in archive.read("saved-evidence.jsonl").splitlines()]
        assert len(rows) == 2 and all(row["provenance"]["live_run_id"] == run for row in rows)
        assert all(row["evidence"]["measurement_status"] == "withheld" for row in rows)
        assert "shot_id" in archive.read("shots.csv").decode()
        assert not info["sensor_exposure_timing_verified"] and not info["physical_accuracy_validated_by_export"]
        clips = [name for name in archive.namelist() if name.endswith("/recording.json")]
        assert len(clips) == 2
        for name in clips:
            recording = json.loads(archive.read(name))
            candidate = recording["candidate_diagnostic"]
            assert candidate["decision"] == "accepted" and candidate["run_id"] == run
            assert not candidate["physically_validated"]
            first = recording["frames"][0]
            clip_bytes = archive.read(name.removesuffix("recording.json") + first["file"])
            assert sha256(clip_bytes).hexdigest() == first["sha256"]
    return info



def _check_packaged_calibration_routes(call):
    # Prove the packaged lazy imports resolve without touching either camera.
    try:
        call("static-camera-pair-review", {"id": "a" * 32, "secondary_id": "a" * 32})
    except HTTPError as error:
        assert error.code == 422 and "two distinct" in json.load(error)["error"]
    else:
        raise AssertionError("Static review must reject the same recording twice")

    result = call("club-studio-face-review", {
        "axes": {"centre": [0, 0, 0], "toe": [-25, 0, 0], "top": [0, 16, 0],
                 "view_outward": [0, 0, 1]},
        "fit": [[x, y, 0] for x in (-30, -10, 10, 30) for y in (-10, 10)],
        "held_out": [[x, y, 0] for x in (-20, 20) for y in (-15, 15)],
        "scale": {
            "reference": {"endpoints": [[-16, 1, 0], [16, 1, 0]], "measured_mm": 32},
            "check": {"endpoints": [[-12, -15, 0], [-12, 15, 0]], "measured_mm": 30},
            "max_error_mm": .15, "confirmed_readings": True,
        },
        "surface": "planar", "face_handedness": "right", "confirmed_review": True,
    })
    assert result["anatomical_toe_in_source_coordinates"] == [-1, 0, 0]
    assert result["axes_in_source_coordinates"][2] == [0, 0, 1]
    assert result["physically_validated"] is False



def _check_packaged_face_landmarks(origin, post):
    fixture = post("/api/test/usb-training/prepare-face-landmarks", {})
    _, unauthorized_post = _requests(origin, token="")
    endpoint = "/api/face-impact/camera-setup/multiview-face-landmarks"
    try:
        unauthorized_post(endpoint, fixture["request"])
    except HTTPError as error:
        assert error.code == 403
    else:
        raise AssertionError("A missing portable authorization must not access the face review")
    checked = post(endpoint, fixture["request"])
    assert not checked["metric_impact_ready"] and not checked["face_origin_known"]
    assert not checked["physically_validated"]
    assert len(checked["fit_images"]) == 3 and len(checked["validation_images"]) == 2
    for point in checked["landmarks"]:
        truth = fixture["known_xyz_board_mm"][point["label"]]
        assert max(abs(value - expected) for value, expected in zip(point["xyz_board_mm"], truth)) < 1



def _check_packaged_surface_review(post):
    fixture = post("/api/test/usb-training/prepare-face-surface", {})
    endpoint = "/api/face-impact/camera-setup/multiview-face-surface"
    request = fixture["request"]
    shape = post(endpoint, request)
    assert not shape["metric_impact_ready"] and not shape["physically_validated"]
    assert abs(shape["scale_check_error_mm"]) < .05
    assert abs(shape["bulge_radius_mm"] - 250) < 1 and abs(shape["roll_radius_mm"] - 180) < 1
    assert not set(shape["physical_fit_point_ids"]) & set(shape["physical_check_point_ids"])
    try:
        post(endpoint, {**request, "scale_check": {"measured_mm": 31, "confirmed_independent": True}})
    except HTTPError as error:
        assert error.code == 422 and "disagrees with checkerboard millimeters" in json.load(error)["error"]
    else:
        raise AssertionError("A wrong independent span must not produce a reviewed face surface")


def _expect_status(post, path, body, status, message=None):
    try:
        post(path, body)
    except HTTPError as error:
        assert error.code == status
        if message:
            assert message in json.load(error)["error"]
    else:
        raise AssertionError(f"{path} should return {status}")


def _check_packaged_surface_fit_proposals(origin, post):
    """Run the actual native routes, not a browser response fixture."""
    fixture = post("/api/test/usb-training/prepare-fit-texture", {})
    hashes_path = "/api/test/usb-training/fit-texture-hashes"
    before = post(hashes_path, {})
    request = fixture["request"]
    roles = ("surface-1", "surface-2", "surface-7", "surface-8")
    points = "marker_pixels_px"
    fields = {
        group: [
            {**row, points: {key: row[points][key] for key in roles}}
            for row in rows
        ]
        for group, rows in request["annotations"].items()
    }
    prefix = "/api/face-impact/camera-setup/"
    candidate = post(prefix + "multiview-marker-calibration", {
        **request, "annotations": fields,
    })
    profile = {
        "club": "Synthetic texture fixture", "camera_identity": candidate["camera_identity"],
        "mode": candidate["mode"], "calibration_json": request["optics_candidate_json"],
        "reference_px": [fields["fit_views"][0][points][key] for key in roles],
    }
    selected = {"player_id": "fixture-player", "club_id": "fixture-club", "profile": profile}
    sidecar = post(prefix + "club-marker-geometry-review", {
        **selected, "candidate_json": json.dumps(candidate), "marker_ids_by_reference_index": roles,
    })["sidecar"]
    access = {
        "id": request["id"], "optics_candidate_json": request["optics_candidate_json"],
        "rigid_board_attachment_confirmed": True,
        "named_club_review": {
            **selected, "marker_review": sidecar, "confirmed_same_assembly": True,
        },
    }
    _, unauthorized = _requests(origin, token="")
    plan_path = prefix + "multiview-suggest-views"
    _expect_status(unauthorized, plan_path, access, 403)
    plan = post(plan_path, access)
    assert [row["index"] for row in plan["fit_views"]] == [0, 1, 2]
    assert [row["index"] for row in plan["validation_views"]] == [3, 4]
    for group in plan:
        for actual, original in zip(plan[group], fields[group], strict=True):
            assert actual == {"index": original["index"], "frame_sha256": original["frame_sha256"]}
    with_receipts = post(plan_path, {**access, "include_board_receipts": True})
    assert with_receipts["club_board"] == candidate["club_board"]
    for group, receipt_key in (("fit_views", "fit_images"), ("validation_views", "validation_images")):
        by_index = {row["index"]: row["ordered_board_pixels_sha256"] for row in sidecar[receipt_key]}
        for actual, legacy in zip(with_receipts[group], plan[group], strict=True):
            assert actual == {**legacy, "ordered_board_pixels_sha256": by_index[legacy["index"]]}
    fit_request = {
        **access, "confirmed_source_observation": True,
        "source": plan["fit_views"][0], "target": plan["fit_views"][1],
        "observed_points": {"surface-1": fixture["known_match_pixels"][0], "surface-2": [40, 40]},
    }
    fit_path = prefix + "multiview-face-fit-proposal"
    _expect_status(unauthorized, fit_path, fit_request, 403)
    checked = post(fit_path, fit_request)
    assert checked["evidence_class"] == "suggested_correspondence_requires_review"
    assert checked["physically_validated"] is False and checked["observation_saved"] is False
    assert checked["source"] == fit_request["source"] and checked["target"] == fit_request["target"]
    assert checked["proposals"][0]["pixel_xy"] == fixture["known_match_pixels"][1]
    assert checked["proposals"][1]["pixel_xy"] is None
    assert checked["proposals"][1]["reason"] == "insufficient_source_texture"
    _expect_status(post, fit_path, {**fit_request, "target": plan["validation_views"][0]}, 422, "fitting")
    _expect_status(post, fit_path, {
        **fit_request, "target": {**fit_request["target"], "frame_sha256": "0" * 64},
    }, 422, "fitting")
    _expect_status(post, fit_path, {
        **fit_request, "observed_points": {"check-1": [40, 40]},
    }, 422, "fitting")
    assert post(hashes_path, {}) == before
    return {"fit_views": len(plan["fit_views"]), "check_views": len(plan["validation_views"]),
            "proposed": 1, "withheld": 1, "original_file_hashes_unchanged": True}


def _check_packaged_native_contact_sequences(get, call, live, training):
    """Drive the production loopback routes through positive and missing native receipts."""
    evidence = {}
    for case, connect in (
        ("consecutive", "connect-metric"), ("missing", "connect-metric-missing-receipts"),
    ):
        prepared = training(connect)
        assert prepared["connected"]
        club = prepared["club"]
        _wait(lambda: json.loads(get("/api/camera/usb/status")),
              lambda status: status.get("identity", {}).get("opened") == club["camera_identity"]
              and status.get("delivered_size"),
              "Metric fixture did not deliver original frames")
        started = call("continuous-live-start", {
            "threshold": 100, "minimum_area": 160, "marker_threshold": 210,
            "capture_window": {"pre_frames": 7, "post_frames": 3},
            "player_id": "generated-player", "club_id": "generated-wood",
            "club_profile": {**club, "live_metric_setup": prepared["setup"]},
        })["live"]
        assert started["metric_profile_ready"], started
        try:
            _wait(live, lambda status: status["registration_stage"] == "ready_for_shot",
                  "Metric fixture did not lock onto the original ball")
            assert training("play")["playing"]
            outcome = _wait(live, lambda status: status["confirmed_count"] == 1,
                            "Metric fixture did not register the synthetic shot")
            shot = outcome["latest_shot"]
            assert shot["physically_validated"] is False
            if case == "consecutive":
                assert outcome["supported_impact_count"] == 1, shot
                assert shot["measurement_status"] == "calibrated_input_estimate"
                metric = shot["live_metric"]
                assert metric["sensor_contact_time_known"] is metric["physically_validated"] is False
                bindings = metric["fit_diagnostics"]["endpoints"]
                first, second = [row["native_delivery_sequence"] for row in bindings]
                assert type(first) is int and second == first + 1
            else:
                assert outcome["supported_impact_count"] == 0, shot
                assert shot["measurement_status"] == "withheld"
                assert not shot.get("live_metric")
                assert "uninterrupted Media Foundation delivery evidence" in shot["failure_reason"]
            evidence[case] = {"registered": 1, "status": shot["measurement_status"],
                              "physically_validated": False}
        finally:
            assert call("continuous-live-stop")["live"]["state"] == "stopped"
    return evidence


def _exercise(origin):
    get, post = _requests(origin)

    def call(action, body=None):
        return post("/api/face-impact/camera-setup/" + action, body or {})

    def live():
        return call("continuous-live-status")["live"]

    def training(action):
        return post("/api/test/usb-training/" + action, {})

    _wait(lambda: get("/api/camera/usb/status"), bool, "Packaged USB fixture never answered")
    assert training("connect")["connected"]
    _wait(lambda: json.loads(get("/api/camera/usb/status")),
          lambda x: x.get("identity", {}).get("opened") == "synthetic-training-camera"
          and x.get("delivered_size"),
          "Packaged training fixture never delivered its native-mode raster")
    current = call("continuous-live-start", {
        "threshold": 220, "minimum_area": 200, "marker_threshold": 100,
        "capture_window": {"pre_frames": 7, "post_frames": 3},
        "diagnostic_limit_mib": 40,
    })["live"]
    run = current["run_id"]
    assert current["retain_candidate_diagnostics"] and not current["retain_original_clips"]
    assert training("play")["playing"]
    after = _wait(live, lambda status: status["confirmed_count"] == 2 and status["candidate_diagnostic_count"] == 2,
                  "Packaged training did not save two distinct shots and candidate clips")
    assert after["supported_impact_count"] == 0 and after["latest_eligible_shot"] is None
    assert after["latest_shot"]["measurement_status"] == "withheld"
    assert after["processing_diagnostics"]["detector"]["samples"] > 0
    assert call("continuous-live-stop")["live"]["state"] == "stopped"
    _check_packaged_calibration_routes(call)
    ticket = call("continuous-live-diagnostic-bundle", {"run_id": run, "include_originals": True, "include_session_results": True})["download"]
    verified = _check_archive(get(ticket), run)
    _check_packaged_face_landmarks(origin, post)
    _check_packaged_surface_review(post)
    verified["fit_proposal_smoke"] = _check_packaged_surface_fit_proposals(origin, post)
    verified["native_contact_sequence_smoke"] = _check_packaged_native_contact_sequences(
        get, call, live, training,
    )
    return verified


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [str(args.fixture.resolve())]
    if args.fixture.suffix == ".py":
        command.insert(0, sys.executable)
    env = {**os.environ, "OPENFLIGHT_USB_TEST_PORT": str(port)}
    with subprocess.Popen(command, env=env, stdout=sys.stderr) as process:
        try:
            print(json.dumps(_exercise(f"http://127.0.0.1:{port}")))
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
