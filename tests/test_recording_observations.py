"""Controlled observations. No physical timing or impact claim."""
import cv2 as cv
import numpy as np

from openflight.camera.recording_observations import BallContinuity, ball_observation


def test_ball_and_small_bright_reflections_are_separated():
    raster = np.zeros((120, 160), np.uint8)
    cv.circle(raster, (60, 55), 12, 180, -1)
    cv.circle(raster, (64, 56), 3, 250, -1)
    cv.circle(raster, (90, 75), 2, 255, -1)
    assert ball_observation(raster, 145, 180)["x"] == 60
    cv.circle(raster, (110, 75), 12, 180, -1)
    assert ball_observation(raster, 145, 180) is None


def test_occlusion_and_duplicate_frames_do_not_confirm_departure():
    tracker = BallContinuity()
    ball = {"x": 40, "y": 45, "radius": 10}
    assert [tracker.observe(ball, False) for _ in range(3)] == ["ball_candidate", "ball_candidate", "ball_stable"]
    assert tracker.observe(None, False) == "ball_temporarily_occluded"
    assert tracker.observe(ball, False) == "ball_stable"
    moved = {**ball, "x": 64}
    assert tracker.observe(moved, False) == "ball_departure_candidate"
    assert tracker.observe(moved, True) == "ball_detection_uncertain"
    assert tracker.observe({**ball, "x": 76}, False) == "ball_departure_candidate"
    assert tracker.observe({**ball, "x": 83}, False) == "ball_departed"


def test_static_reflection_and_extended_occlusion_cannot_confirm_departure():
    tracker = BallContinuity()
    ball = {"x": 30, "y": 45, "radius": 10}
    for _ in range(3):
        tracker.observe(ball, False)
    reflection = {**ball, "x": 58}
    assert [tracker.observe(reflection, False) for _ in range(4)] == ["ball_departure_candidate"] * 4
    assert [tracker.observe(None, False) for _ in range(6)][-1] == "ball_not_detected"
    assert tracker.observe(reflection, False) == "ball_candidate"


def test_reversal_restarts_unconfirmed_departure():
    tracker = BallContinuity()
    ball = {"x": 40, "y": 45, "radius": 10}
    for _ in range(3):
        tracker.observe(ball, False)
    assert tracker.observe({**ball, "x": 54}, False) == "ball_departure_candidate"
    assert tracker.observe({**ball, "x": 16}, False) == "ball_departure_candidate"
    assert tracker.observe(ball, False) == "ball_stable"


def test_interval_summary_keeps_zero_and_backwards_samples():
    from openflight.camera.recording_observations import _intervals

    frames = [{"clock": value} for value in (0, 0, 16_000, 15_000, None, 50_000)]
    assert _intervals(frames, "clock", 1000) == {
        "count": 3, "min": -1, "median": 0, "max": 16, "zero_count": 1, "negative_count": 1,
    }


def test_nonadjacent_duplicate_and_sequence_gap_break_offline_continuity():
    from hashlib import sha256
    from io import BytesIO

    from openflight.camera.recording_observations import analyze_recording

    entries = []
    data = BytesIO()
    for index, (x, shade, sequence) in enumerate(((45, 110, 1), (45, 111, 2), (45, 112, 3),
                                                  (64, 113, 4), (45, 110, 5), (79, 114, 7))):
        raster = np.zeros((120, 160), np.uint8)
        cv.circle(raster, (x, 55), 12, shade, -1)
        payload = raster.tobytes()
        entries.append({"index": index, "offset": data.tell(), "size": len(payload),
                        "sha256": sha256(payload).hexdigest(), "host_timestamp_ns": index * 1_000_000,
                        "driver_sample": {"delivery_sequence": sequence, "sample_time_100ns": index // 3 * 160_000}})
        data.write(payload)
    report = analyze_recording(data, {
        "id": "fixture", "state": "complete", "app_sha": "synthetic",
        "mode": {"width": 160, "height": 120, "pixel_format": "GRAY8"},
        "frames": entries, "result": {},
    }, 90, 200, 4)
    assert report["frames"][4]["duplicate_of_index"] == 0
    assert report["frames"][4]["adjacent_duplicate"] is False
    assert report["frames"][4]["state"] == "ball_detection_uncertain"
    assert report["frames"][5]["delivery_sequence_delta"] == 2
    assert report["frames"][5]["state"] == "ball_candidate"
    assert report["departure_observed_index"] is None
    assert report["driver_intervals_ms"]["zero_count"] == 4


def test_ball_fallback_finds_raster_with_faint_bridge_and_bright_fragments():
    from openflight.camera.recording_observations import ball_observation

    raster = np.zeros((80, 120), dtype=np.uint8)
    cv.circle(raster, (60, 40), 10, 85, -1)
    raster[37:44, 54:58] = 125
    raster[37:44, 62:66] = 125
    observation = ball_observation(raster, 100, 25)
    assert observation is not None
    assert (observation["x"], observation["y"]) == (60, 40)


def test_optional_real_shot_replay_treats_nv12_chroma_only_changes_as_repeated_luma():
    from hashlib import sha256
    from io import BytesIO

    from openflight.camera.recording_observations import analyze_recording

    entries = []
    data = BytesIO()
    for index, (x, shade, chroma) in enumerate((
        (45, 170, 125), (45, 170, 126), (45, 171, 126), (45, 170, 128), (74, 175, 130),
    )):
        raster = np.zeros((120, 160), np.uint8)
        cv.circle(raster, (x, 55), 12, shade, -1)
        payload = raster.tobytes() + bytes([chroma]) * (raster.size // 2)
        entries.append({
            "index": index, "offset": data.tell(), "size": len(payload),
            "sha256": sha256(payload).hexdigest(), "host_timestamp_ns": index * 1_000_000,
            "driver_sample": {"delivery_sequence": index + 1},
        })
        data.write(payload)
    manifest = {
        "id": "test", "state": "complete", "app_sha": "synthetic",
        "mode": {"width": 160, "height": 120, "pixel_format": "NV12", "format": 2, "numerator": 210, "denominator": 1},
        "frames": entries, "result": {},
    }
    legacy = analyze_recording(data, manifest, 140, 200, 4)
    optional = analyze_recording(data, manifest, 140, 200, 4, include_real_shot_tracking=True)
    replay = optional.pop("real_shot_tracking")
    assert optional == legacy
    assert legacy["unique_payloads"] == 5 and legacy["repeated_payloads"] == 0
    assert [row["duplicate_of_index"] for row in legacy["frames"]] == [None] * 5
    assert [row["duplicate"] for row in replay["frames"]] == [False, True, False, True, False]
    assert replay["luma_frame_counts"] == {
        "reviewed": 5, "unique": 3, "repeated": 2, "distinct_payloads_with_repeated_luma": 2,
    }
    assert not replay["sensor_exposure_known"]
    assert not replay["shots"]
