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
    assert tracker.observe({**ball, "x": 76}, False) == "ball_departed"
