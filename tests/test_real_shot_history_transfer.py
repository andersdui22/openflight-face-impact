"""Media-free automatic-shot metadata transfer, using Flask and real SQLite."""

import json

import pytest

from openflight.camera.offline_session_archive import OfflineSessionArchive

SESSION = "a" * 32
FIRST = "b" * 32
SECOND = "c" * 32


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    from openflight import server

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "fixture-token")
    archive_path = tmp_path / "source.sqlite3"
    client = server.app.test_client()

    def use_archive(path):
        monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", path)

    def call(action, data=None, *, token=True):
        headers = {"X-OpenFlight-Camera-Setup": "1"}
        if token:
            headers["X-OpenFlight-Physical-Camera"] = "fixture-token"
        return client.post("/api/face-impact/camera-setup/" + action, headers=headers, json=data or {})

    use_archive(archive_path)
    return archive_path, use_archive, call


def live(archive, shot):
    archive.save({
        "session_id": SESSION, "shot_id": shot, "player_id": "local-player", "club_id": "iron",
        "calibration_id": None, "algorithm_version": "synthetic-fixture", "measurement_status": "withheld",
        "failure_reason": "private diagnostic path", "x_mm": 9, "frames": "raw camera fixture must not leave",
    }, {"source": "synthetic_camera_setup_fixture", "debug_path": "private"}, kind="real_live")


def test_export_restore_and_reopen_never_mixes_estimates_or_hides_source_identity(desktop, tmp_path):
    source, use_archive, call = desktop
    archive = OfflineSessionArchive(source)
    live(archive, FIRST)
    live(archive, SECOND)
    assert archive.exclude_false_live_registration(SESSION, SECOND)
    query = {"filters": {"session_id": SESSION, "club_id": "iron"}}
    assert call("history-transfer-export", query, token=False).status_code == 403
    file = call("history-transfer-export", query).json
    assert [row["shot_id"] for row in file["outcomes"]] == [FIRST, SECOND]
    assert file["outcomes"][0]["excluded_at_utc"] is None
    stamp = file["outcomes"][1]["excluded_at_utc"]
    assert stamp.endswith("+00:00")
    raw = json.dumps(file)
    assert not any(value in raw for value in ("x_mm", "frames", "debug_path", "private"))
    assert call("history-transfer-preview", {"backup": file}).json["local_exists"] == 2

    destination = tmp_path / "dest" / "shots.sqlite3"
    use_archive(destination)
    preview = call("history-transfer-preview", {"backup": file}).json
    assert preview["adds"] == 2 and preview["excluded"] == 1
    assert not destination.exists()
    assert call("history-transfer-restore", {"backup": file, **preview}, token=False).status_code == 403
    assert call("history-transfer-restore", {"backup": file, "preview_sha256": "bad"}).status_code == 422
    restore = {"backup": file, "preview_sha256": preview["preview_sha256"]}
    assert call("history-transfer-restore", restore).json["added"] == 2
    assert call("history-transfer-restore", restore).status_code == 422
    assert call("history-transfer-preview", {"backup": file}).json["unchanged"] == 2
    rows = call("history-transfer-list").json["outcomes"]
    assert {row["session_id"] for row in rows} == {SESSION}
    assert {row["shot_id"] for row in rows} == {FIRST, SECOND}
    assert [row for row in rows if row["shot_id"] == SECOND][0]["excluded_at_utc"] == stamp
    assert call("continuous-outcome-history").json["shots"] == []
    assert call("continuous-outcome-history", {"excluded": True}).json["shots"] == []
    assert call("continuous-metric-analytics").json["counts"]["records"] == 0
    assert not destination.with_suffix(".recordings").exists()
    assert not OfflineSessionArchive(destination).recent_shots("real_live")


def test_strict_backup_validates_and_conflicting_records_stay_unchanged(desktop, tmp_path):
    source, use_archive, call = desktop
    live(OfflineSessionArchive(source), FIRST)
    backup = call("history-transfer-export", {"filters": {"session_id": SESSION}}).json
    row, = backup["outcomes"]
    for extra in ({"metrics": {"x_mm": 3}}, {"physically_validated": True}, {"media": "raw"}):
        invalid = {**backup, "outcomes": [{**row, **extra}]}
        assert call("history-transfer-preview", {"backup": invalid}).status_code == 422
    assert call("history-transfer-preview", {"backup": {**backup, "outcomes": [row, row]}}).status_code == 422
    destination = tmp_path / "other.sqlite3"
    use_archive(destination)
    preview = call("history-transfer-preview", {"backup": backup}).json
    # A change after preview invalidates the planned addition.
    live(OfflineSessionArchive(destination), FIRST)
    assert call("history-transfer-restore", {"backup": backup,
                                             "preview_sha256": preview["preview_sha256"]}).status_code == 422
    assert call("history-transfer-list").json["outcomes"] == []
    third = tmp_path / "third.sqlite3"
    use_archive(third)
    preview = call("history-transfer-preview", {"backup": backup}).json
    assert call("history-transfer-restore", {"backup": backup,
                                             "preview_sha256": preview["preview_sha256"]}).json["added"] == 1
    changed = {**backup, "outcomes": [{**row, "club_id": "different"}]}
    preview = call("history-transfer-preview", {"backup": changed}).json
    assert preview["conflicts"] == 1 and preview["adds"] == 0
    assert call("history-transfer-list").json["outcomes"] == [row]


def test_export_requires_a_session_and_refuses_silent_truncation(desktop):
    source, _, call = desktop
    assert call("history-transfer-export").status_code == 422
    archive = OfflineSessionArchive(source)
    for index in range(101):
        live(archive, format(index, "032x"))
    query = {"filters": {"session_id": SESSION}}
    rejected = call("history-transfer-export", query)
    assert rejected.status_code == 422 and "exceeds 100" in rejected.json["error"]
