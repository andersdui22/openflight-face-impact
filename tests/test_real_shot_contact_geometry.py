"""Synthetic full chain; no physical camera accuracy is inferred."""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.real_shot_metric_review import review_metric_impact


def _fixture():
    mode = {"width": 640, "height": 480}
    identity = {"opened": "synthetic-only"}
    manifest = {"id": "test", "mode": mode, "identity": identity,
                "frames": [{"index": 3, "sha256": "a"}, {"index": 4, "sha256": "b"}]}
    intrinsics = np.array([[650., 0, 320.], [0, 645., 240.], [0, 0, 1.]])
    rodrigues = (cv.Rodrigues(np.array([.22, -.28, .17]))[0] @ np.diag([1., -1., -1.]))
    rotation_vector = cv.Rodrigues(rodrigues)[0]
    translation = np.array([27., -11., 430.])
    radius = 21.3
    coords = np.array([[-35., -20., 0.], [35., -19., 0.], [33., 20., 0.], [-34., 18., 0.]])
    points = cv.projectPoints(coords, rotation_vector, translation, intrinsics, None)[0].reshape(-1, 2)
    endpoints = []
    for i, x in enumerate([8, 10]):
        center = rodrigues @ np.array([x, 6, radius]) + translation
        axis = center / np.linalg.norm(center)
        right = np.cross([0, 1, 0], axis)
        right /= np.linalg.norm(right)
        down = np.cross(axis, right)
        half_angle = np.arcsin(radius / np.linalg.norm(center))
        angle = np.linspace(0, 2 * np.pi, 16, endpoint=False)
        rays = np.cos(half_angle) * axis + np.sin(half_angle) * (
            np.cos(angle)[:, None] * right + np.sin(angle)[:, None] * down
        )
        rim = cv.projectPoints(rays, np.zeros(3), np.zeros(3), intrinsics, None)[0].reshape(-1, 2)
        endpoints.append({
            "index": i + 3, "ball_pixel_evidence": "observed_silhouette_rim",
            "silhouette_rim_px": rim.tolist(),
            "markers": [{"id": str(j), "xy_px": point.tolist(), "status": "observed"}
                        for j, point in enumerate(points)],
        })
    document = {
        "schema": "openflight-contact-evidence-v1", "recording_id": "test",
        "departure_bracket_indexes": [3, 4], "frame_sha256": ["a", "b"],
        "calibration_id": "synthetic", "pose_evidence": "synthetic",
        "ball_evidence": "synthetic", "ball_radius_mm": radius,
        "max_spread_mm": 1.0, "tangency_tolerance_mm": 0.1,
        "face": {"family": "iron", "model_id": "test", "surface": "planar",
                 "width_mm": 80, "height_mm": 50, "evidence_source": "synthetic"},
        "outline_xy_mm": [[-40, -25], [40, -25], [40, 25], [-40, 25]],
        "bound_image_evidence": {
            "optics_candidate": {
                "schema": "openflight-real-shot-calibration-candidate-v1",
                "camera_identity": "synthetic-only", "mode": mode,
                "optics": {"camera_matrix": intrinsics.tolist(), "distortion": [0]*5,
                           "fit_rms_px": 0.1, "held_out_rms_px": [0.1]*3},
            },
            "measured_marker_xyz_mm": {str(i): p.tolist() for i, p in enumerate(coords)},
            "marker_binding_source": "fixture",
            "endpoints": endpoints, "phase_hypotheses": [0.5, 0.3, 0.7],
            "phase_model_evidence": "only a synthetic test",
        },
    }
    return manifest, document


def test_metric_review_derives_a_bounded_estimate_from_two_calibrated_frames():
    manifest, evidence = _fixture()
    result = review_metric_impact(manifest, evidence)
    assert result["hypothesis_method"] == "bound_marker_and_silhouette_interpolation"
    assert result["impact"]["x_mm"] == pytest.approx(9, abs=1e-4)
    assert result["impact"]["y_mm"] == pytest.approx(6, abs=1e-4)
    assert result["impact"]["x_bounds_mm"] == pytest.approx([8.6, 9.4], abs=1e-4)
    assert not result["sensor_contact_time_known"] and not result["physically_validated"]


def test_rejects_an_estimated_dot_or_generic_ir_center():
    manifest, evidence = _fixture()
    endpoint = evidence["bound_image_evidence"]["endpoints"][0]
    endpoint["markers"][0]["status"] = "estimated"
    with pytest.raises(ValueError, match="weak or estimated"):
        review_metric_impact(manifest, evidence)
    endpoint["markers"][0]["status"] = "observed"
    endpoint["ball_pixel_evidence"] = "IR_highlight"
    with pytest.raises(ValueError, match="optical silhouette"):
        review_metric_impact(manifest, evidence)
