"""Synthetic image-plane tracking contracts without physical claims."""
from hashlib import sha256

import numpy as np
import pytest

from openflight.camera.marker_tracking_benchmark import score
from openflight.camera.offline_marker_tracking import MarkerTracker, reference_geometry


POINTS = np.array([[10, 10], [39, 13], [14, 29], [31, 41]], dtype=float)


def test_local_tracking_motion_partial_duplicate_reacquisition_and_gap():
    tracker = MarkerTracker()
    initial = tracker.update(POINTS)
    assert initial["tracks"][1]["id"] == "T1.2"
    angle = 0.26
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    moved = POINTS @ rotation.T + [12, 4]
    partial = tracker.update(moved[[3, 0, 2]])
    assert partial["status"] == "observed"
    assert partial["tracks"][1]["state"] == "occluded"
    assert not partial["tracks"][1]["observed"]
    assert np.allclose(partial["tracks"][1]["position_px"], moved[1])
    assert tracker.update(moved, duplicate=True)["status"] == "duplicate"
    hidden = tracker.update([])
    assert hidden["status"] == "missing"
    assert all(track["state"] == "predicted" for track in hidden["tracks"])
    result = tracker.update(moved[::-1])
    assert result["status"] == "reacquired"
    assert np.allclose([track["position_px"] for track in result["tracks"]], moved)
    assert tracker.update(moved, sequence_delta=2)["status"] == "rejected"
    assert tracker.update(moved)["tracks"][0]["id"] == "T2.1"


def test_rejects_symmetric_and_merged_hypotheses():
    tracker = MarkerTracker()
    square = [[10, 10], [10, 25], [25, 10], [25, 25]]
    tracker.update(square)
    result = tracker.update(np.array(square) + 1)
    assert result["status"] == "ambiguous"
    assert not any(track["observed"] for track in result["tracks"])
    assert tracker.update(None)["status"] == "ambiguous"
    assert not any(track["observed"] for track in tracker.update([[10, 10]])["tracks"])


def test_revisioned_reference_and_benchmark():
    image = b"synthetic immutable reference asset"
    metadata = {
        "schema_version": 1, "coordinate_system": "image_pixels_xy", "revision": "synthetic-1",
        "evidence_class": "synthetic", "provenance": "synthetic unit test",
        "reference_image_sha256": sha256(image).hexdigest(),
        "markers": dict(zip(("P1", "P2", "P3", "P4"), POINTS.tolist())),
    }
    with pytest.raises(ValueError, match="checksum"):
        reference_geometry(metadata, b"wrong")
    tracker = MarkerTracker(reference=reference_geometry(metadata, image))
    first = tracker.update(POINTS[[2, 0, 3, 1]])
    assert first["tracks"][2]["id"] == "P3"
    assert tracker.metadata()["reference"]["revision"] == "synthetic-1"
    assert len(tracker.metadata()["reference"]["sha256"]) == 64
    second = tracker.update(POINTS, duplicate=True)
    truth = [{"position_px": position, "verified_id": label}
             for label, position in metadata["markers"].items()]
    report = score({
        "recording_id": "fixture", "schema_version": 1, "evidence_class": "synthetic",
        "frames": [{"index": 0, "markers": truth}, {"index": 1, "markers": [], "expect": "duplicate"}],
    }, {
        "recording_id": "fixture", "frames": [{"index": 0, "marker_tracking": first},
                                             {"index": 1, "marker_tracking": second}],
    })
    assert report["centroid_tolerances_px"]["1"]["precision"] == 1
    assert report["centroid_tolerances_px"]["3"]["recall"] == 1
    assert report["verified_identity_matches"] == 4
    assert report["identity_switches"] == 0
    assert report["duplicate_correct"] == 1


def test_partial_image_observation_without_geometry_does_not_confirm_identity():
    tracker = MarkerTracker()
    report = tracker.update(POINTS[:3])
    assert report["status"] == "occluded"
    assert len(report["tracks"]) == 3
    assert all(track["observed"] and track["state"] == "tentative" for track in report["tracks"])
    assert tracker.update(POINTS[:3], duplicate=True)["tracks"] == []
    assert tracker.update(POINTS)["tracks"][0]["id"] == "T1.1"
