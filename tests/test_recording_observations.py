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
