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
