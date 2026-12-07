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


@pytest.mark.parametrize("sequences", ({10: 1, 11: 4}, {10: 10}, {10: 4, 11: 4}))
@pytest.mark.parametrize("reverse", (False, True))
def test_four_symmetric_pixels_cannot_reuse_an_angle_across_discontinuous_deliveries(sequences, reverse):
    frames = [_frame(10, hide_fifth=reverse), _frame(11, hide_fifth=not reverse)]
    new_result = match_profile_window(frames, [10, 11], PROFILE, delivery_sequences=sequences)
    clean_result = match_profile_window(frames, [10, 11], PROFILE, delivery_sequences={10: 10, 11: 11})
    assert new_result["frames"][int(not reverse)]["status"] == "ambiguous"
    assert clean_result["frames"][int(not reverse)]["status"] == "matched_partial"
    assert new_result["frames"][int(reverse)]["status"] == "matched_full"


def test_an_anchor_from_another_delivery_run_cannot_veto_local_marker_slots():
    rows = [_frame(10), _frame(11, hide_fifth=True), _frame(12, 90)]
    result = match_profile_window(rows, [10, 11], PROFILE, delivery_sequences={10: 4, 11: 5, 12: 8})
    assert result["frames"][1]["marker_evidence"] == ["observed"] * 4 + ["estimated"]
    assert result["frames"][1]["angle_relative_to_anchor_deg"] == pytest.approx(0.)
    assert result["frames"][2]["angle_relative_to_anchor_deg"] == pytest.approx(90.)


def test_partial_matching_cannot_skip_a_frame_with_unrecorded_delivery_number():
    rows = [_frame(10), _frame(11, duplicate=True), _frame(12, hide_fifth=True)]
    absent = match_profile_window(rows, [10, 11], PROFILE, delivery_sequences={10: 4, 12: 6})
    present = match_profile_window(rows, [10, 11], PROFILE, delivery_sequences={10: 4, 11: 5, 12: 6})
    assert absent["frames"][2]["status"] == "ambiguous"
    assert present["frames"][2]["status"] == "matched_partial"


def test_original_symmetric_reflections_do_not_inherit_ids_after_a_native_jump():
    import cv2 as cv
    import numpy as np

    from openflight.camera.real_shot_tracking import RealShotTracker

    def reported(gap):
        tracker = RealShotTracker(club_profile=PROFILE)
        for index, ball_x in enumerate((30, 30, 30, 30, 45, 59, 72)):
            image = np.zeros((180, 180), np.uint8)
            cv.circle(image, (ball_x, 145), 9, 180, -1)
            if index >= 3:
                for x, y in (REFERENCE if index == 3 else REFERENCE[:4]):
                    cv.circle(image, (x, y), 2, 255, -1)
            tracker.observe_image(image, index, delivery_sequence=index + (gap if index >= 4 else 0))
        shot, = tracker.report()["shots"]
        assert shot["departure_bracket_indexes"] == [3, 4]
        return shot["contact_pose_2d"]["endpoints"][1]

    assert reported(0)["status"] == "matched_partial"
    ambiguous = reported(2)
    assert ambiguous["status"] == "ambiguous"
    assert ambiguous["positions_px"] == []


def test_explicit_native_discontinuity_breaks_marker_history_only_before_that_frame():
    rows = [_frame(10), _frame(11, hide_fifth=True), _frame(12), _frame(13, hide_fifth=True)]
    result = match_profile_window(
        rows, [10, 11], PROFILE,
        delivery_sequences={10: 5, 11: 6, 12: 7, 13: 8},
        delivery_discontinuities={11},
    )
    assert result["frames"][1]["status"] == "ambiguous"
    assert result["frames"][2]["status"] == "matched_full"
    assert result["frames"][3]["status"] == "matched_partial"
