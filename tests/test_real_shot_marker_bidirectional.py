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
