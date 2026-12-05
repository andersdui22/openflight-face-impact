"""Exports are complete, session-scoped and explicit about unverified estimates."""

from csv import DictReader
from hashlib import sha256
from io import StringIO

import pytest

from openflight.camera.live_result_csv import live_result_csv
from openflight.camera.offline_session_archive import OfflineSessionArchive

_SESSION = "a" * 32
_OTHER = "b" * 32


def _save(archive, sequence, *, session=_SESSION, outcome="withheld", supported=False, exclude=False, clip=None):
    key = f"{sequence:032x}"
    evidence = {
        "shot_id": key, "session_id": session, "player_id": "player", "club_id": "club",
        "club_label": "=club", "player_label": "\t+player",
        "algorithm_version": "test-version", "measurement_status": outcome,
        "failure_reason": "No Independent rim", "physically_validated": False,
        "calibration_id": "calibration", "departure_bracket_indexes": [9, 10],
        # Intentionally unsafe legacy fields: never write them without validated impact evidence.
        "x_mm": 123.0, "y_mm": 456.0,
    }
    if clip:
        evidence["replay_recording_id"] = clip
    provenance = {"source": "synthetic_camera_setup_fixture"}
    if supported:
        evidence["live_metric"] = {
            "hypothesis_method": "automatic_optical_rim_and_approach_crossing",
            "sensor_contact_time_known": False, "physically_validated": False,
            "status": "calibrated_input_estimate", "geometry_revision": "a" * 64,
            "club_model_id": "iron", "outline_xy_mm": [[-40, -25], [40, -25], [40, 25], [-40, 25]],
            "departure_bracket_indexes": [9, 10],
            "impact": {"x_mm": -3.2, "y_mm": 5.2, "physically_validated": False,
                       "x_bounds_mm": [-3.5, -2.9], "y_bounds_mm": [4.9, 5.4]},
        }
        provenance["original_luma_sha256"] = [
            sha256(f"{key}{side}".encode()).hexdigest() for side in ("left", "right")
        ]
    archive.save(evidence, provenance, kind="real_live")
    if exclude:
        assert archive.exclude_false_live_registration(session, key)
    return key


def _decode(archive, data):
    session, lines = live_result_csv(archive, data)
    assert session == _SESSION
    text = "".join(lines)
    assert text.startswith("\ufeff")
    return list(DictReader(StringIO(text.lstrip("\ufeff"))))


def test_exports_entire_session_beyond_history_page_and_keeps_outcomes_distinct(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    for i in range(260):
        _save(archive, i)
    good = _save(archive, 270, outcome="calibrated_input_estimate", supported=True)
    incomplete = _save(archive, 271, outcome="calibrated_input_estimate")
    excluded = _save(archive, 272, outcome="calibrated_input_estimate", supported=True, exclude=True)
    _save(archive, 271, session=_OTHER)
    rows = {r["shot_id"]: r for r in _decode(archive, {"session_id": _SESSION})}
    assert len(rows) == 263
    assert {r["physical_validation"] for r in rows.values()} == {"not_validated"}
    assert rows[good]["export_status"] == "conditional_estimate"
    assert rows[good]["conditional_x_mm"] == "-3.2"
    assert rows[good]["conditional_y_high_mm"] == "5.4"
    assert rows[good]["club_label"] == "'=club"
    assert rows[good]["player_label"] == "'\t+player"
    assert rows[incomplete]["export_status"] == "not_export_eligible"
    assert rows[excluded]["export_status"] == "excluded"
    assert rows[excluded]["excluded_at_utc"]
    assert all(r["conditional_x_mm"] == "" for shot, r in rows.items() if shot != good)
    assert len(archive.recent_shots("real_live", filters={"session_id": _SESSION})) == 200


def test_selected_rows_require_exact_session_ids_and_do_not_mix_imports(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    target = _save(archive, 1)
    other = _save(archive, 2, session=_OTHER)
    archive.save({"shot_id": "c" * 32, "session_id": _SESSION}, {}, kind="imported_live_metadata")
    [result] = _decode(archive, {"session_id": _SESSION, "shot_ids": [target]})
    assert result["shot_id"] == target
    assert result["export_status"] == "withheld"
    for ids in ([target, other], ["c" * 32]):
        with pytest.raises(ValueError, match="does not belong"):
            live_result_csv(archive, {"session_id": _SESSION, "shot_ids": ids})
    for ids in ([target, target], [], ["invalid"]):
        with pytest.raises(ValueError, match="distinct shots"):
            live_result_csv(archive, {"session_id": _SESSION, "shot_ids": ids})


def test_portable_only_route_streams_csv_without_an_active_camera(tmp_path, monkeypatch):
    from openflight import server

    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-token")
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    archive_path = tmp_path / "shots.sqlite3"
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", archive_path)
    _save(OfflineSessionArchive(archive_path), 1)
    client = server.app.test_client()
    route = "/api/face-impact/camera-setup/continuous-live-results-csv"
    headers = {"X-OpenFlight-Camera-Setup": "1"}
    assert client.post(route, json={"session_id": _SESSION}, headers=headers).status_code == 403
    response = client.post(route, json={"session_id": _SESSION}, headers={
        **headers, "X-OpenFlight-Physical-Camera": "test-token",
    })
    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("text/csv")
    assert response.headers["Cache-Control"] == "no-store"
    assert "openflight-results-" in response.headers["Content-Disposition"]
    assert response.get_data().startswith(b"\xef\xbb\xbf")


def test_selected_session_zip_keeps_exact_originals_only_on_request(tmp_path, monkeypatch):
    import json
    from io import BytesIO
    from zipfile import ZipFile

    from openflight import server
    from openflight.camera.live_session_bundle import session_bundle

    path = tmp_path / "shots.sqlite3"
    archive = OfflineSessionArchive(path)
    root = tmp_path / "native"
    clip = "d" * 32
    shot = _save(archive, 1, clip=clip)
    _save(archive, 2)
    _save(archive, 3, session=_OTHER)
    raw = bytes(range(48))
    clip_path = root / clip
    clip_path.mkdir(parents=True)
    (clip_path / "frames.bin").write_bytes(raw)
    (clip_path / "frames.jsonl").write_text(json.dumps({
        "index": 0, "offset": 0, "size": len(raw), "sha256": sha256(raw).hexdigest(),
        "host_timestamp_ns": 10, "driver_sample": {"delivery_sequence": 1},
    }) + "\n")
    (clip_path / "recording.json").write_text(json.dumps({
        "schema": "openflight-continuous-v1", "id": clip, "source": "synthetic_camera_setup_fixture",
        "camera_session_id": _SESSION, "mode": {"width": 8, "height": 6, "pixel_format": "GRAY8"},
        "automatic_shot": {"live_shot_id": shot},
    }))
    (clip_path / "result.json").write_text(json.dumps({"state": "complete", "written": 1}))
    _, output, size = session_bundle(archive, root, {"session_id": _SESSION}, False)
    with output, ZipFile(output) as package:
        assert size > 0 and package.testzip() is None
        assert set(package.namelist()) == {"shots.csv", "saved-evidence.jsonl", "manifest.json"}
        manifest = json.loads(package.read("manifest.json"))
        assert manifest["shots"] == manifest["shots_without_included_originals"] == 2

    from openflight.camera import continuous_recording_routes as routes

    monkeypatch.setattr(routes, "_root", lambda: root)
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-bundle-token")
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", path)
    client = server.app.test_client()
    url = "/api/face-impact/camera-setup/continuous-live-session-export"
    headers = {"X-OpenFlight-Camera-Setup": "1"}
    selection = {"session_id": _SESSION, "shot_ids": [shot], "include_originals": True}
    assert client.post(url, json=selection, headers=headers).status_code == 403
    response = client.post(url, json=selection, headers={**headers, "X-OpenFlight-Physical-Camera": "test-bundle-token"})
    assert response.status_code == 200, response.json
    ticket = response.json["download"]
    downloaded = client.get(ticket)
    assert downloaded.status_code == 200
    assert client.get(ticket).status_code == 404
    with ZipFile(BytesIO(downloaded.data)) as package:
        assert package.testzip() is None
        assert package.read(f"originals/{shot}/frames/00000.bin") == raw
        assert json.loads(package.read(f"originals/{shot}/recording.json"))["frames"][0]["host_timestamp_ns"] == 10
        assert json.loads(package.read("manifest.json"))["original_clips"] == 1
        assert len(package.read("saved-evidence.jsonl").splitlines()) == 1
        assert package.read("shots.csv").decode().splitlines()[-1].endswith("not_validated")

    (clip_path / "frames.bin").write_bytes(bytes(48))
    with pytest.raises(ValueError, match="SHA-256"):
        session_bundle(archive, root, {"session_id": _SESSION, "shot_ids": [shot]}, True)


def test_latest_eligible_impact_keeps_exact_saved_binding_and_exclusions(tmp_path):
    from openflight.camera.real_shot_metric_history import latest_eligible_live_impact

    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    eligible = "calibrated_input_estimate"
    good = _save(archive, 270, outcome=eligible, supported=True)
    dismissed = _save(archive, 271, outcome=eligible, supported=True, exclude=True)
    _save(archive, 272, session=_OTHER, outcome=eligible, supported=True)
    reference = {
        "shot_id": dismissed, "session_id": _SESSION, "player_id": "player", "club_id": "club",
        "recording_source": "synthetic_camera_setup_fixture", "calibration_revision": "a" * 64,
    }
    selected = latest_eligible_live_impact(archive, reference)
    assert selected["shot_id"] == good
    assert selected["measurement_status"] == eligible
    assert not selected["physically_validated"]
    for field, value in (("club_id", "another"), ("player_id", "another"), ("calibration_revision", "b" * 64),
                         ("recording_source", "media_foundation_live"), ("session_id", None)):
        assert latest_eligible_live_impact(archive, {**reference, field: value}) is None
    archive.exclude_false_live_registration(_SESSION, good)
    assert latest_eligible_live_impact(archive, reference) is None
    archive.exclude_false_live_registration(_SESSION, dismissed, restore=True)
    assert latest_eligible_live_impact(archive, reference)["shot_id"] == dismissed


def test_live_status_supplies_existing_estimate_without_changing_latest_departure(tmp_path, monkeypatch):
    from openflight import server
    from openflight.camera import continuous_recording_routes as routes

    archive_path = tmp_path / "shots.sqlite3"
    archive = OfflineSessionArchive(archive_path)
    eligible = "calibrated_input_estimate"
    good = _save(archive, 270, outcome=eligible, supported=True)
    withheld = _save(archive, 271)
    latest = {
        "shot_id": withheld, "session_id": _SESSION, "player_id": "player", "club_id": "club",
        "recording_source": "synthetic_camera_setup_fixture", "calibration_revision": "a" * 64,
        "failure_reason": "No independent rim",
    }

    class ActiveRun:
        metadata = {"source": "synthetic_camera_setup_fixture"}

        def status(self):
            return {"latest_shot": latest}

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", archive_path)
    monkeypatch.setattr(routes, "_live", ActiveRun())
    with server.app.test_request_context():
        status = routes.recording_action("continuous-live-status", None, {}, physical_authorized=True)
        assert status["live"]["latest_shot"] == latest
        assert status["live"]["latest_eligible_shot"]["shot_id"] == good
        assert archive.exclude_false_live_registration(_SESSION, good)
        status = routes.recording_action("continuous-live-status", None, {}, physical_authorized=True)
        assert status["live"]["latest_shot"] == latest
        assert status["live"]["latest_eligible_shot"] is None
