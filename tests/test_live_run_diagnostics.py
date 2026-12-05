"""Automatic-run diagnostic export has constant storage and no camera image output."""

from test_real_shot_metric_history import local_review  # noqa: F401

from openflight.camera import continuous_recording_routes
from openflight.camera.live_run_diagnostics import LiveRunDiagnostics


def test_keeps_only_recent_candidate_metadata():
    log = LiveRunDiagnostics()
    for pos in range(80):
        log.record("unconfirmed_continued_ball_motion", (pos, pos + 1), pos + 2)
    state = log.snapshot()
    assert state["candidate_events_total"] == 80
    assert state["earlier_events_omitted"] == 48
    assert len(state["recent_candidate_events"]) == 32
    assert state["recent_candidate_events"][0]["departure_bracket_indexes"] == [48, 49]
    assert state["recent_candidate_events"][-1]["decision_frame_index"] == 81
    state["recent_candidate_events"][0]["departure_bracket_indexes"].clear()
    assert log.snapshot()["recent_candidate_events"][0]["departure_bracket_indexes"] == [48, 49]


def test_diagnostics_endpoint_requires_portable_authorization_and_exact_run(
    local_review, monkeypatch,  # noqa: F811
):
    _, _, call, _ = local_review

    class Run:
        run_id = "current"

        def diagnostics(self):
            return {"run_id": self.run_id}

    monkeypatch.setattr(continuous_recording_routes, "_live", Run())
    action = "continuous-live-run-diagnostics"
    assert call(action, {"run_id": "current"}, desktop=False).status_code == 403
    assert call(action, {"run_id": "old"}).status_code == 409
    result = call(action, {"run_id": "current"})
    assert result.status_code == 200 and result.json == {"run_id": "current"}
    assert result.headers["Cache-Control"] == "no-store"


def test_run_bundle_ticket_is_bound_to_desktop_run_and_only_downloads_once(local_review, monkeypatch):  # noqa: F811
    import io
    import json
    from zipfile import ZipFile

    from openflight.server import app

    _, _, call, _ = local_review

    class Run:
        run_id = "a" * 32

        def diagnostic_export_snapshot(self, include):
            assert not include
            return {"run_id": self.run_id, "candidate_diagnostic_recordings": 0}, ()

    monkeypatch.setattr(continuous_recording_routes, "_live", Run())
    action = "continuous-live-diagnostic-bundle"
    body = {"run_id": Run.run_id, "include_originals": False}
    assert call(action, body, desktop=False).status_code == 403
    assert call(action, {**body, "run_id": "other"}).status_code == 409
    ticket = call(action, body).json["download"]
    client = app.test_client()
    result = client.get(ticket)
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    with ZipFile(io.BytesIO(result.data)) as archive:
        assert set(archive.namelist()) == {"run-diagnostics.json", "manifest.json"}
        assert json.loads(archive.read("manifest.json"))["candidate_recordings"] == 0
    assert client.get(ticket).status_code == 404
