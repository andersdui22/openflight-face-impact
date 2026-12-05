"""Metric reviews use the same local archive without mixing synthetic and physical evidence."""

import json
from hashlib import sha256

import pytest
from test_real_shot_metric_review import _evidence

from openflight.camera.offline_session_archive import OfflineSessionArchive


@pytest.fixture
def local_review(tmp_path, monkeypatch):
    from openflight import server
    from openflight.camera import continuous_recording_routes as routes

    archive_path = tmp_path / "session.sqlite3"
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    monkeypatch.setattr(routes, "_job", None)
    monkeypatch.setattr(routes, "_producer_sha", lambda: "a" * 40)
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", archive_path)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-camera-token")
    client = server.app.test_client()
    recording_id = "1" * 32
    path = archive_path.with_suffix(".recordings") / recording_id
    path.mkdir(parents=True)
    metadata = {
        "id": recording_id, "schema": "openflight-continuous-v1", "source": "synthetic_camera_setup_fixture",
        "camera_session_id": "test-session", "mode": {"width": 4, "height": 2, "pixel_format": "GRAY8"},
        "created_unix_ns": 1684650000000000000,
    }
    (path / "recording.json").write_text(json.dumps(metadata), encoding="utf-8")
    (path / "frames.bin").write_bytes(b"0123456789abcdef")
    hashes = [sha256(payload).hexdigest() for payload in (b"01234567", b"89abcdef")]
    (path / "frames.jsonl").write_text("\n".join(
        json.dumps({"index": index, "sha256": digest, "size": 8, "offset": index * 8})
        for index, digest in enumerate(hashes)
    ) + "\n", encoding="utf-8")
    evidence = {**_evidence(), "recording_id": recording_id, "frame_sha256": hashes}
    profile = {"playerId": "alice", "playerName": "Alice", "clubId": "6i", "clubName": "Six iron", "guest": False}

    def call(action, data=None, *, desktop=True):
        headers = {"X-OpenFlight-Camera-Setup": "1"}
        if desktop:
            headers["X-OpenFlight-Physical-Camera"] = "test-camera-token"
        return client.post("/api/face-impact/camera-setup/" + action, json=data or {}, headers=headers)

    request = {"id": recording_id, "evidence": evidence, "history_profile": profile}
    return archive_path, path, call, request


def test_archived_review_is_durable_and_excludes_pixels(local_review):
    archive_path, _, call, request = local_review
    assert call("continuous-metric-history", desktop=False).status_code == 403
    apply = call("continuous-impact-review", request)
    assert apply.status_code == 200
    assert apply.json["archived"]
    stored = call("continuous-metric-history").json["shots"]
    assert len(stored) == 1
    assert stored[0]["impact"]["radial_mm"] == pytest.approx(15)
    assert not stored[0]["physically_validated"]
    assert stored[0]["profile"] == request["history_profile"]
    assert stored[0]["analysis_sha"] == "a" * 40
    assert stored[0]["session_id"] == "test-session"
    assert call("continuous-impact-review", request).json["shot_id"] == stored[0]["shot_id"]
    assert len(call("continuous-metric-history").json["shots"]) == 1
    assert "hypotheses" not in stored[0] and "native_payload" not in stored[0]
    archive = OfflineSessionArchive(archive_path)
    assert archive.list_sessions() == []
    assert archive.load("test-session") is None
    archive.save({"session_id": "test-session", "shot_id": "live-1", "x_mm": None}, {}, kind="real_live")
    archive.save({"session_id": "test-session", "shot_id": "demo-1"}, {})
    assert archive.list_sessions()[0]["shot_count"] == 1
    assert archive.load("test-session")["shots"][0]["evidence"]["shot_id"] == "demo-1"
    assert archive.recent_shots("real_live")[0]["evidence"]["shot_id"] == "live-1"
    assert len(call("continuous-metric-history").json["shots"]) == 1


def test_no_archive_for_guest_or_unverified_frame_but_stores_abstention(local_review):
    _, path, call, request = local_review
    selected = request["history_profile"]
    assert call("continuous-impact-review", {**request, "history_profile": {**selected, "guest": True}}).status_code == 422
    assert call("continuous-impact-review", {**request, "history_profile": None}).json["impact"]
    assert call("continuous-metric-history").json["shots"] == []
    request["evidence"]["hypotheses"][1]["ball_center_camera_mm"][0] += 10
    abstained = call("continuous-impact-review", request).json
    assert abstained["archived"] and abstained["impact"] is None
    assert abstained["failure_reason"] == "insufficient_contact_evidence"
    (path / "frames.bin").write_bytes(b"not-the-recording")
    response = call("continuous-impact-review", request)
    assert response.status_code == 422 and "SHA-256" in response.json["error"]
    assert len(call("continuous-metric-history").json["shots"]) == 1


def test_metric_write_failure_does_not_claim_commit(local_review):
    archive_path, _, call, request = local_review
    archive_path.mkdir()
    result = call("continuous-impact-review", request)
    assert result.status_code == 200
    assert result.json["history_error"] == "Metric history write failed."
    assert not result.json.get("archived")


def test_review_history_keeps_older_rows_available(local_review):
    archive_path, _, call, _ = local_review
    archive = OfflineSessionArchive(archive_path)
    for index in range(203):
        archive.save({"session_id": "test", "shot_id": f"metric-{index}"}, {}, kind="real_metric_review")
    first = call("continuous-metric-history").json
    assert first["has_older"] is True
    assert len(first["shots"]) == 200 and first["shots"][0]["shot_id"] == "metric-3"
    older = call("continuous-metric-history", {"offset": 200}).json
    assert older["has_older"] is False
    assert [entry["shot_id"] for entry in older["shots"]] == ["metric-0", "metric-1", "metric-2"]
    assert call("continuous-metric-history", {"offset": -1}).status_code == 422


def test_live_outcome_filters_and_exact_false_registration_scope(local_review):
    archive_path, _, call, _ = local_review
    archive = OfflineSessionArchive(archive_path)
    for session, shot, player, club in (
        ("a", "shot-1", "alice", "iron"), ("a", "shot-2", "bob", "driver"),
        ("b", "shot-1", "alice", "iron"),
    ):
        evidence = {"session_id": session, "shot_id": shot, "player_id": player, "club_id": club,
                    "measurement_status": "withheld", "x_mm": None, "y_mm": None}
        archive.save(evidence, {"source": "synthetic_camera_setup_fixture"}, kind="real_live")
    archive.save({"session_id": "a", "shot_id": "review"}, {}, kind="real_metric_review")
    assert call("continuous-outcome-history", desktop=False).status_code == 403
    response = call("continuous-outcome-history", {"filters": {"player_id": "alice", "club_id": "iron"}})
    assert response.status_code == 200
    assert {row["session_id"] for row in response.json["shots"]} == {"a", "b"}
    assert set(response.json["options"]["player_id"]) == {"alice", "bob"}
    assert call("continuous-outcome-history", {"filters": {"date_from": "2999-01-01"}}).json["shots"] == []
    assert call("continuous-outcome-history", {"filters": {"date_from": "2027-02-01",
                                                          "date_to": "2026-02-01"}}).status_code == 422
    assert call("continuous-outcome-history", {"filters": {"x": "anything"}}).status_code == 422
    assert call("continuous-exclude-outcome", {"session_id": "a", "shot_id": "review"}).json == {"updated": False}
    assert call("continuous-exclude-outcome", {"session_id": "a", "shot_id": "shot-1"},
                desktop=False).status_code == 403
    assert call("continuous-exclude-outcome", {"session_id": "a", "shot_id": "shot-1"}).json == {"updated": True}
    assert len(archive.recent_shots("real_metric_review")) == 1
    assert {(row["evidence"]["session_id"], row["evidence"]["shot_id"])
            for row in archive.recent_shots("real_live")} == {("a", "shot-2"), ("b", "shot-1")}
    assert call("continuous-exclude-outcome", {"session_id": "a", "shot_id": "shot-1",
                                               "restore": True}).json == {"updated": True}
    assert len(archive.recent_shots("real_live")) == 3


def test_explicit_excluded_history_is_paged_filterable_and_restorable(local_review):
    archive_path, _, call, _ = local_review
    archive = OfflineSessionArchive(archive_path)
    for index in range(202):
        shot_id = f"excluded-{index}"
        archive.save({"session_id": "session", "shot_id": shot_id, "player_id": "alice",
                      "club_id": "iron", "measurement_status": "withheld"}, {}, kind="real_live")
        assert archive.exclude_false_live_registration("session", shot_id)
    archive.save({"session_id": "session", "shot_id": "included",
                  "player_id": "bob", "club_id": "driver"}, {}, kind="real_live")
    excluded = {"excluded": True, "filters": {"player_id": "alice", "club_id": "iron"}}

    assert call("continuous-outcome-history", excluded, desktop=False).status_code == 403
    assert call("continuous-outcome-history", {"excluded": "true"}).status_code == 422
    assert call("continuous-outcome-history").json["options"]["player_id"] == ["bob"]
    report = call("continuous-outcome-history", excluded).json
    assert report["has_older"] and len(report["shots"]) == 200
    assert report["options"]["player_id"] == ["alice"]
    old = call("continuous-outcome-history", {**excluded, "offset": 200}).json
    assert not old["has_older"]
    assert [item["shot_id"] for item in old["shots"]] == ["excluded-0", "excluded-1"]
    assert all(item["excluded_at_utc"].endswith("+00:00") for item in old["shots"])
    assert call("continuous-outcome-history", {**excluded, "filters": {"player_id": "bob"}}).json["shots"] == []
    assert call("continuous-exclude-outcome", {"session_id": "session", "shot_id": "excluded-0",
                                               "restore": True}).json == {"updated": True}
    reopened = OfflineSessionArchive(archive_path)
    assert {row["evidence"]["shot_id"] for row in reopened.iter_shots("real_live")} == {"excluded-0", "included"}
    assert len(reopened.recent_shots("real_live", limit=500, excluded=True)) == 201
    assert call("continuous-metric-history").json["shots"] == []
