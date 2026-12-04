"""Synthetic before/after checks for image-plane shot tracking.

These fixtures are generated in memory. They are not golf recordings and
they do not establish physical face-impact accuracy.
"""

import numpy as np

from openflight.camera.real_shot_tracking import (
    measure_synthetic_sequence,
    synthetic_two_shot_sequence,
)
from openflight.camera.recording_observations import analyze_recording


def test_synthetic_tracker_improves_legacy_diagnostics_without_physical_claim():
    sequence = synthetic_two_shot_sequence()
    report, metrics = measure_synthetic_sequence(sequence)

    assert sequence["evidence_class"] == "synthetic"
    assert report["physically_validated"] is False
    assert report["sensor_exposure_known"] is False
    assert metrics["legacy_confirmed_departures"] == 1
    assert metrics["candidate_confirmed_departures"] == 2
    assert metrics["legacy_departure_error_frames"] > 1.5
    assert metrics["candidate_departure_error_frames"] < 0.5
    assert metrics["candidate_second_shot_error_frames"] < 0.5
    assert len(metrics["legacy_clubhead_generations"]) > 1
    assert metrics["candidate_clubhead_generations"] == [1]
    assert metrics["candidate_ball_lock_error_px"] < metrics["legacy_ball_jitter_px"]
    assert metrics["candidate_near_ball_markers"] > metrics["legacy_near_ball_markers"]
    assert metrics["shot_coordinate_status"][0] == "explicit_face_model_mm"
    assert metrics["shot_coordinate_status"][1] == "outside_marker_quadrilateral"
    shot = report["shots"][0]
    assert shot["x_mm"] is not None and abs(shot["x_mm"]) < 22
    assert metrics["legacy_face_mm"] is None
    assert metrics["first_shot_mm_error"] < 1.5
    assert shot["calibration_id"] is None
    assert shot["sensor_exposure_timestamp"] is None


def test_recording_analysis_keeps_legacy_fields_and_adds_real_shots_on_request():
    sequence = synthetic_two_shot_sequence()
    payload = b"".join(frame.tobytes() for frame in sequence["frames"])
    entries = []
    offset = 0
    for index, frame in enumerate(sequence["frames"]):
        size = frame.nbytes
        entries.append(
            {
                "index": index,
                "offset": offset,
                "size": size,
                "sha256": _sha(frame.tobytes()),
                "host_timestamp_ns": index * 1_000_000,
                "driver_sample": {"delivery_sequence": index + 1},
            }
        )
        offset += size
    from io import BytesIO

    manifest = {
        "id": "synthetic-i1",
        "state": "complete",
        "app_sha": "synthetic",
        "mode": {"width": 160, "height": 120, "pixel_format": "GRAY8"},
        "frames": entries,
        "result": {},
    }
    default = analyze_recording(BytesIO(payload), manifest, 140, 80, 4)
    tracked = analyze_recording(
        BytesIO(payload),
        manifest,
        140,
        80,
        4,
        include_real_shot_tracking=True,
        face_corners_mm=sequence["face_corners_mm"],
    )
    assert "real_shot_tracking" not in default
    assert default["departure_observed_index"] == tracked["departure_observed_index"]
    assert len(tracked["real_shot_tracking"]["shots"]) == 2
    assert tracked["real_shot_tracking"]["evidence_class"] == "unverified_image_sequence"
    assert np.isfinite(tracked["real_shot_tracking"]["shots"][0]["contact_frame_estimate"])


def _sha(payload):
    from hashlib import sha256

    return sha256(payload).hexdigest()


def test_ball_departure_across_missing_frames_has_a_bracket_but_no_contact_point():
    from openflight.camera.real_shot_tracking import RealShotTracker

    frames = synthetic_two_shot_sequence()["frames"]
    tracker = RealShotTracker()
    for index, frame in enumerate(frames[:17]):
        tracker.observe_image(np.zeros_like(frame) if 10 <= index <= 12 else frame, index)

    shot, = tracker.report()["shots"]
    assert shot["departure_confirmed_index"] == 14
    assert shot["departure_bracket_indexes"] == [9, 13]
    assert shot["contact_frame_estimate"] is None
    assert shot["coordinate_frame_index"] is None
    assert shot["coordinate_status"] == "unavailable"
    assert shot["marker_positions_px"] is None
