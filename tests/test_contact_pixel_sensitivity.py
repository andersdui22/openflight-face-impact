"""One-pixel stress tests must not replace real or missing image evidence."""

from copy import deepcopy

from openflight.camera.contact_pixel_sensitivity import review_contact_pixel_sensitivity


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
    assert len(changes) == 8
    assert result["groups"] == dict.fromkeys(
        ("single_marker_shift", "ball_rim_translation"),
        {"attempted": 8, "supported": 0, "max_shift_mm": None},
    )
