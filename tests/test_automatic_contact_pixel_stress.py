"""Reproducible small input perturbations through the automatic Face Impact solver."""

from copy import deepcopy

import numpy as np
import pytest
from test_real_shot_live_metric import _scene

from openflight.camera.real_shot_live_metric import estimate_live_metric
from openflight.camera.real_shot_tracking import _shot_ball

# pylint: disable=protected-access

_OFFSETS = ((-1, 0), (1, 0), (0, -1), (0, 1))


def _position(result):
    assert result["physically_validated"] is result["sensor_contact_time_known"] is False
    return np.array([result["impact"]["x_mm"], result["impact"]["y_mm"]])


def _change_input(group, source, endpoint, offset, marker_index):
    profile, observations, report, shot = source
    dx, dy = offset
    if group == "marker":
        relabeled = deepcopy(shot)
        marker = relabeled["local_clubhead"]["frames"][endpoint]["positions_px"][marker_index]
        marker[0] += dx
        marker[1] += dy
        return profile, observations, report, relabeled
    observations, report = deepcopy(observations), deepcopy(report)
    frame = observations[endpoint][1].image
    original_ball = frame == 195  # The known synthetic disk, not a way to segment real footage.
    moved_ball = np.roll(original_ball, (dy, dx), axis=(0, 1))
    frame[original_ball] = 26
    if np.any(frame[moved_ball] != 26):
        return None  # The perturbation would overwrite an independently rendered reflector.
    frame[moved_ball] = 195
    ball, source_label = _shot_ball(frame, 100, 160)
    report["frames"][endpoint].update(ball=ball, ball_source=source_label)
    return profile, observations, report, shot


def _stress(source, group, baseline):
    nominal = _position(baseline)
    impact = baseline["impact"]
    lower = [impact["x_bounds_mm"][0], impact["y_bounds_mm"][0]]
    upper = [impact["x_bounds_mm"][1], impact["y_bounds_mm"][1]]
    attempted = untested = rejected = outside = 0
    shifts = []
    for endpoint in range(2):
        for offset in _OFFSETS:
            indices = range(len(source[0].marker_ids)) if group == "marker" else (None,)
            for index in indices:
                attempted += 1
                shifted = _change_input(group, source, endpoint, offset, index)
                if shifted is None:
                    untested += 1
                    continue
                try:
                    estimate = estimate_live_metric(*shifted)
                except ValueError:
                    rejected += 1
                    continue
                position = _position(estimate)
                shifts.append(float(np.linalg.norm(position - nominal)))
                outside += not np.all((position >= lower) & (position <= upper))
    return {
        "attempted": attempted, "untested_overlap": untested, "withheld": rejected,
        "estimated": len(shifts), "outside_phase_band": outside,
        "largest_change_mm": max(shifts, default=None),
    }


@pytest.mark.parametrize("curved", (False, True), ids=("plane", "curved"))
def test_contact_input_shift_is_separate_from_contact_phase_band(curved):
    source = _scene(curved, fast=True)
    nominal = estimate_live_metric(*source)
    np.testing.assert_allclose(_position(nominal), [0, 5], atol=1.5)
    marker = _stress(source, "marker", nominal)
    rim = _stress(source, "rim", nominal)
    for name, result in (("marks", marker), ("rim", rim)):
        print(f"{curved=} {name}: {result}")
        assert result["attempted"] == sum(
            result[key] for key in ("untested_overlap", "withheld", "estimated")
        )
    assert marker["attempted"] == (40 if curved else 32)
    assert marker["estimated"] > 0
    assert marker["outside_phase_band"] > 0
    assert rim["attempted"] == 8
    if curved:
        assert rim["untested_overlap"] == 8
        assert rim["largest_change_mm"] is None
    else:
        assert rim["estimated"] > 0
        assert rim["outside_phase_band"] > 0
    assert estimate_live_metric(*source) == nominal
