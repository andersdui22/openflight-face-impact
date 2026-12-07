"""Contradictory neighboring pose anchors cannot confirm a symmetric partial match."""

from math import cos, radians, sin

import pytest

from openflight.camera.real_shot_marker_profile import match_profile_window

REFERENCE = [[80, 80], [120, 80], [120, 120], [80, 120], [91, 85]]
PROFILE = {"club": "fixture five-dot", "reference_px": REFERENCE}


def _frame(index, angle=0, *, hide_fifth=False, duplicate=False):
    rot = radians(angle)
    points = [[100 + cos(rot) * (x - 100) - sin(rot) * (y - 100),
               100 + sin(rot) * (x - 100) + cos(rot) * (y - 100)]
              for x, y in (REFERENCE[:-1] if hide_fifth else REFERENCE)]
    return {"index": index, "marker_candidates_px": points, "marker_strong_candidates_px": points,
            "duplicate": duplicate}


def _result(far_angle, *, duplicate=False, weak=False, reverse=False):
    rows = [_frame(10), _frame(11, hide_fifth=True), _frame(12, far_angle, duplicate=duplicate)]
    if weak:
        rows[2]["marker_strong_candidates_px"] = rows[2]["marker_candidates_px"][:-1]
    bracket = [12, 13] if reverse else [10, 11]
    return {f["index"]: f for f in match_profile_window(rows, bracket, PROFILE)["frames"]}


@pytest.mark.parametrize("reverse", (False, True))
def test_two_independent_full_anchors_with_conflicting_slots_withhold_middle(reverse):
    result = _result(90, reverse=reverse)
    assert result[11]["status"] == "ambiguous"
    assert result[11]["positions_px"] == []
    assert result[10]["status"] == result[12]["status"] == "matched_full"


def test_same_assignments_or_unavailable_second_anchor_keep_existing_partial_coverage():
    for result in (_result(5), _result(90, duplicate=True), _result(90, weak=True)):
        assert result[11]["status"] == "matched_partial"
        assert result[11]["observed"] == [True, True, True, True, False]
        assert result[11]["marker_evidence"][-1] == "estimated"


def test_conflict_reason_survives_contact_summary_and_export_for_distinct_frames_only():
    from types import SimpleNamespace

    from openflight.camera.live_contact_evidence_summary import (
        saved_tracking_trace,
        summarize_contact_evidence,
    )
    from openflight.camera.real_shot_marker_profile import CONFLICTING_CONTINUITY

    result = _result(90)
    matched = result[11]
    assert matched["marker_assignment_reason"] == CONFLICTING_CONTINUITY
    assert "marker_assignment_reason" not in result[10]
    sample = SimpleNamespace(driver_sample={})
    report = {"frames": [
        {"index": i, "duplicate": False, "ball_source": "configured"} for i in result
    ]}
    shot = {"local_clubhead": {"marker_count": 5, "frames": list(result.values())}}
    for duplicate in (False, True):
        inputs = [(10, sample, False), (11, sample, duplicate)]
        summary = summarize_contact_evidence(inputs, report, shot, [10, 11], metric_profile_ready=True)
        endpoint = summary["endpoints"][1]
        trace = saved_tracking_trace(inputs, report, shot)["frames"][1]
        for row in (endpoint, trace):
            assert row.get("marker_assignment_reason") == (None if duplicate else CONFLICTING_CONTINUITY)
        assert endpoint["marker_evidence"] is None
        assert not trace["marker_observations"] and not trace["estimated_markers"]


def test_four_strong_dots_anchor_tracking_over_five_dots_with_two_weak_centers():
    weaker = _frame(10, 65)
    weaker["marker_strong_candidates_px"] = weaker["marker_candidates_px"][:3]
    stronger = _frame(11)
    stronger["marker_candidates_px"].pop(0)
    result = match_profile_window([weaker, stronger], [10, 11], PROFILE)
    assert result["anchor_index"] == 11
    measured = result["frames"][1]
    assert measured["status"] == "matched_partial"
    assert measured["angle_relative_to_anchor_deg"] == pytest.approx(0.)
    assert measured["observed"] == [False, True, True, True, True]
    assert measured["marker_evidence"] == ["estimated", "observed", "observed", "observed", "observed"]


def test_unique_four_strong_dots_reacquire_over_three_dot_angle_alias():
    from openflight.camera.real_shot_marker_profile import GEOMETRIC_REACQUISITION

    earlier = _frame(10, 65)
    later = _frame(11)
    later["marker_candidates_px"].pop(0)
    result = match_profile_window([earlier, later], [10, 11], PROFILE)
    assert result["anchor_index"] == 10
    current = result["frames"][1]
    assert current["candidate_policy"] == GEOMETRIC_REACQUISITION
    assert current["angle_relative_to_anchor_deg"] == pytest.approx(0.)
    assert current["observed"] == [False, True, True, True, True]
    assert current["marker_evidence"] == ["estimated", "observed", "observed", "observed", "observed"]


def test_partial_reacquisition_does_not_promote_a_weak_fourth_dot():
    from openflight.camera.real_shot_marker_profile import GEOMETRIC_REACQUISITION

    earlier = _frame(10, 65)
    later = _frame(11)
    later["marker_candidates_px"].pop(0)
    later["marker_strong_candidates_px"] = later["marker_candidates_px"][:3]
    current = match_profile_window([earlier, later], [10, 11], PROFILE)["frames"][1]
    assert current.get("candidate_policy") != GEOMETRIC_REACQUISITION
