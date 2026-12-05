"""Small deterministic live negatives: no false shot is allowed into the archive."""

import cv2 as cv
import numpy as np
import pytest
from test_live_shot_recording import _frame, _live

_CASES = (
    "shoe", "leg", "walk", "hand-place", "hand-remove", "slow-roll",
    "practice-swing", "club-waggle", "ball-hidden", "reflection", "lighting",
)


def _ball(scene, x, y=60, radius=10):
    cv.circle(scene, (x, y), radius, 235, -1)  # pylint: disable=no-member


def _markers(scene, x, y):
    for dx, dy in ((-13, -7), (15, -6), (-16, 8), (17, 10), (1, -8)):
        cv.circle(scene, (x + dx, y + dy), 2, 250, -1)  # pylint: disable=no-member


def _negative(scene, case, frame):
    moving = 9 <= frame < 23
    step = frame - 9
    address = 67
    if case == "hand-place":
        if moving:
            x = max(address, 117 - step * 6)
            cv.ellipse(scene, (x + 25, 50), (31, 29), 0, 0, 360, 92, -1)  # pylint: disable=no-member
            _ball(scene, x)
        elif frame >= 23:
            _ball(scene, address)
        return
    if not moving:
        if frame < 9 or case in ("practice-swing", "club-waggle", "ball-hidden", "lighting"):
            _ball(scene, address)
        return
    x = min(135, address + 6 * (step + 1))
    if case in ("shoe", "hand-remove"):
        cv.ellipse(scene, (x - 22, 68), (35, 22), 30, 0, 360, 104, -1)  # pylint: disable=no-member
        _ball(scene, x)
    elif case in ("leg", "walk"):
        cv.rectangle(scene, (x - 25, 3), (x + 4, 112), 111, -1)  # pylint: disable=no-member
        _ball(scene, x)
    elif case == "slow-roll":
        _ball(scene, address + step + 1)
    elif case == "practice-swing":
        _markers(scene, 30 + step * 6, 48)
        if step not in (6, 7):
            _ball(scene, address)
    elif case == "club-waggle":
        _ball(scene, address)
        _markers(scene, 38 + (step % 4) * 2, 62)
    elif case == "ball-hidden":
        if step >= 4:
            _ball(scene, address)
    elif case == "reflection":
        _ball(scene, x, 60, radius=4)
        _markers(scene, 30 + step * 5, 35)
    elif case == "lighting":
        scene[:, max(0, 20 + 4 * step):min(160, 94 + 4 * step)] = 62
        if step % 2:
            _ball(scene, address)


@pytest.mark.parametrize("case", _CASES)
def test_live_negative_sequences_do_not_save_shots(case):
    shots = []
    live = _live(lambda evidence, _provenance: shots.append(evidence) or evidence, window=(15, 12))
    live._ball_options.update(ball_threshold=180, ball_minimum_area=120)
    live._tracker.ball_threshold = 180
    live._tracker.ball_minimum_area = 120
    try:
        for index in range(50):
            scene = np.full((120, 160), 32, dtype=np.uint8)
            _negative(scene, case, index)
            live._observe(index, _frame(index, scene, content_index=index))
    finally:
        live.stop()
        assert live.finished.wait(2)
    assert live.status()["error"] is None
    assert not shots, live.status()["latest_shot"]
