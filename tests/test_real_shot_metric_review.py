"""Integration boundaries for a calibrated-evidence review."""

from copy import deepcopy

import pytest

from openflight.camera.real_shot_metric_review import review_metric_impact


def _evidence():
    return {
        "schema": "openflight-contact-evidence-v1",
        "recording_id": "sample",
        "departure_bracket_indexes": [0, 1],
        "frame_sha256": ["left", "right"],
        "calibration_id": "synthetic-only",
        "pose_evidence": "known synthetic pose",
        "ball_evidence": "known synthetic sphere",
        "face": {
            "family": "iron", "model_id": "test", "surface": "planar",
            "width_mm": 80, "height_mm": 50, "evidence_source": "synthetic planar geometry",
        },
        "outline_xy_mm": [[-40, -25], [40, -25], [40, 25], [-40, 25]],
        "ball_radius_mm": 21.335,
        "max_spread_mm": 2.0,
        "tangency_tolerance_mm": 0.1,
        "hypotheses": [
            {
                "rotation": [[0, 0, 1], [1, 0, 0], [0, 1, 0]],
                "translation_mm": [10, 40, 300],
                "ball_center_camera_mm": [31.335, 40+x, 300+y],
            }
            for x, y in [(12, -9), (11, -9), (12, -8)]
        ],
    }


def test_calibrated_evidence_yields_labelled_candidate_and_uncertainty_bounds():
    manifest = {"id": "sample", "frames": [{"index": 0, "sha256": "left"}, {"index": 1, "sha256": "right"}]}
    evidence = _evidence()
    result = review_metric_impact(manifest, evidence)
    assert result["status"] == "calibrated_input_estimate"
    assert result["impact"]["radial_mm"] == pytest.approx(15)
    assert result["impact"]["y_bounds_mm"] == pytest.approx((-9, -8))
    assert not result["physically_validated"]
    evidence["frame_sha256"].reverse()
    with pytest.raises(ValueError, match="frame hashes"):
        review_metric_impact(manifest, evidence)


def test_no_metric_point_for_missing_contact():
    manifest = {"id": "sample", "frames": [{"index": 0, "sha256": "left"}, {"index": 1, "sha256": "right"}]}
    evidence = deepcopy(_evidence())
    evidence["hypotheses"][1]["ball_center_camera_mm"][0] += 10
    assert review_metric_impact(manifest, evidence)["impact"] is None
