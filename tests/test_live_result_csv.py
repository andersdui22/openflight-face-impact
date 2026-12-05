"""Exports are complete, session-scoped and explicit about unverified estimates."""

from csv import DictReader
from hashlib import sha256
from io import StringIO

import pytest

from openflight.camera.live_result_csv import live_result_csv
from openflight.camera.offline_session_archive import OfflineSessionArchive

_SESSION = "a" * 32
_OTHER = "b" * 32


def _save(archive, sequence, *, session=_SESSION, outcome="withheld", supported=False, exclude=False):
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
