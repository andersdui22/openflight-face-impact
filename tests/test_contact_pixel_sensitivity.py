"""One-pixel stress tests must not replace real or missing image evidence."""

import math
from copy import deepcopy

from openflight.camera.contact_pixel_sensitivity import (
    review_contact_pixel_sensitivity,
    review_paired_contact_pixel_sensitivity,
)


def test_single_endpoint_changes_no_inputs_and_counts_off_image_and_abstention():
    endpoints = [
        {"markers": [{"id": "a", "xy_px": [0, 0]}], "silhouette_rim_px": [[0, 0], [1, 1]]},
        {"markers": [{"id": "b", "xy_px": [2, 2]}], "silhouette_rim_px": [[2, 2], [1, 1]]},
    ]
    baseline = deepcopy(endpoints)
    changes = []

    def reject_all(variant):
        assert sum(a != b for a, b in zip(variant, baseline)) == 1
        assert variant != baseline
        changes.append(variant)
        return None

    result = review_contact_pixel_sensitivity(
        endpoints, (3, 3), {"x_mm": 1.0, "y_mm": 2.0}, reject_all
    )
    assert endpoints == baseline
    assert len(changes) == 12
    for group in ("single_marker_shift", "ball_rim_translation"):
        assert result["groups"][group] == {"attempted": 8, "supported": 0, "max_shift_mm": None}
    assert result["groups"]["ball_rim_radial"] == {
        "attempted": 4, "supported": 0, "max_shift_mm": None,
    }


def test_coherent_rim_size_moves_points_radially_without_changing_originals():
    centre = (48, 36)
    points = [[centre[0] + 10 * math.cos(a * math.pi / 12),
               centre[1] + 8 * math.sin(a * math.pi / 12)] for a in range(24)]
    endpoints = [
        {"markers": [], "silhouette_rim_px": deepcopy(points)},
        {"markers": [], "silhouette_rim_px": deepcopy(points)},
    ]
    baseline = deepcopy(endpoints)
    changes = []

    def evaluate(variant):
        changed = [a for a, b in zip(variant, baseline) if a != b]
        assert len(changed) == 1
        pairs = changed[0]["silhouette_rim_px"]
        radial = [math.dist(shifted, centre) - math.dist(original, centre)
                  for shifted, original in zip(pairs, points, strict=True)]
        if all(abs(abs(change) - 1) < 1e-5 for change in radial):
            changes.append(radial[0])
            return {"x_mm": 1 + 2 * radial[0], "y_mm": 2}
        return None

    value = review_contact_pixel_sensitivity(
        endpoints, (120, 100), {"x_mm": 1, "y_mm": 2}, evaluate,
    )
    assert endpoints == baseline
    assert len(changes) == 4
    assert sum(change > 0 for change in changes) == 2
    group = value["groups"]["ball_rim_radial"]
    assert group["attempted"] == group["supported"] == 4
    assert abs(group["max_shift_mm"] - 2) < 1e-5
    assert value["physically_validated"] is False



def test_joint_stress_keeps_common_and_opposing_biases_separate():
    original = {"markers": [{"id": "A", "xy_px": [10, 10]}], "silhouette_rim_px": [[15, 20], [20, 25]]}
    baseline = [deepcopy(original), deepcopy(original)]
    inputs = deepcopy(baseline)

    def evaluate(rows):
        changed, = [row for row in rows if row != original]
        marker = [value - ref for value, ref in zip(
            changed["markers"][0]["xy_px"], original["markers"][0]["xy_px"], strict=True,
        )]
        delta = [value - ref for value, ref in zip(
            changed["silhouette_rim_px"][0], original["silhouette_rim_px"][0], strict=True,
        )]
        return {"x_mm": 1 + math.dist(marker, delta), "y_mm": 2}

    result = review_contact_pixel_sensitivity(inputs, (32, 32), {"x_mm": 1, "y_mm": 2}, evaluate)
    assert inputs == baseline
    assert result["groups"]["common_marker_rim_translation"] == {
        "attempted": 8, "supported": 8, "max_shift_mm": 0.0,
    }
    assert result["groups"]["opposing_marker_rim_translation"] == {
        "attempted": 8, "supported": 8, "max_shift_mm": 2.0,
    }
    assert result["physically_validated"] is False

def test_paired_check_distinguishes_relative_and_whole_frame_shifts_without_mutation():
    original = {
        "markers": [{"id": "A", "xy_px": [32, 32]}],
        "silhouette_rim_px": [[40 + 10 * math.cos(a * math.pi / 12),
                               45 + 8 * math.sin(a * math.pi / 12)] for a in range(24)],
    }
    inputs = [deepcopy(original), deepcopy(original)]
    baseline = deepcopy(inputs)

    def evaluate(rows):
        assert len(rows) == 2 and all(row != original for row in rows)
        gaps = []
        for row in rows:
            gaps.append([
                (r - base_r) - (m - base_m)
                for r, base_r, m, base_m in zip(
                    row["silhouette_rim_px"][0], original["silhouette_rim_px"][0],
                    row["markers"][0]["xy_px"], original["markers"][0]["xy_px"], strict=True,
                )
            ])
        return {"x_mm": 1 + math.hypot(*(a + b for a, b in zip(*gaps, strict=True))),
                "y_mm": 2 + math.dist(*gaps)}

    response = review_paired_contact_pixel_sensitivity(
        inputs, (100, 100), {"x_mm": 1, "y_mm": 2}, evaluate,
    )
    assert inputs == baseline
    assert response["method"] == "two_endpoint_coupled_pixel_stress"
    assert not response["physically_validated"]
    assert response["groups"]["same_whole_frame_translation"]["max_shift_mm"] == 0
    assert response["groups"]["same_relative_translation"]["max_shift_mm"] == 4
    assert response["groups"]["opposite_endpoint_relative_translation"]["max_shift_mm"] == 4
    assert response["groups"]["same_ball_rim_size"]["supported"] == 2
