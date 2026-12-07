"""Stationary original observations with null or independently known occlusion."""

import numpy as np
import pytest

from openflight.camera.multiframe_optical_rim import review_stationary_rim

Y, X = np.indices((150, 170))
CENTER = (80, 70)
RADIUS = 25
MASKS = (X < 64, X > 96, Y < 54, Y > 86)


def _window():
    base = np.hypot(X - CENTER[0], Y - CENTER[1]) <= RADIUS
    frames = []
    for mask in MASKS:
        frame = np.where(base, 165, 28).astype(np.uint8)
        frame[mask] = 220
        frames.append(frame)
    return frames


def _review(frames, masks=MASKS):
    return review_stationary_rim(
        frames, independently_known_masks=masks, center_xy_px=CENTER,
        radius_px=RADIUS, thresholds=(75, 110, 142), clip_level=250,
    )


def test_corroborates_complementary_native_edges_with_same_stationary_geometry():
    frames = _window()
    result = _review(frames)
    assert result.angular_span_deg > 335
    assert result.fitted_center_xy_px == pytest.approx(CENTER, abs=1)
    assert result.fitted_radius_px == pytest.approx(RADIUS, abs=1)
    assert result.physically_validated is False
    for ray in result.support:
        assert len(ray) >= 2
        for index, (x, y) in ray:
            assert not MASKS[index][y, x]
            assert frames[index][y, x] == 165
            assert np.any(frames[index][y-1:y+2, x-1:x+2] == 28)


def test_refuses_missing_edges_without_occlusion_evidence():
    frames = _window()
    with pytest.raises(ValueError):
        _review(frames, (None,) * 4)


def test_moving_edge_cannot_be_voted_away_by_other_frames():
    frames = _window()
    frames[0] = np.roll(frames[0], 3, axis=1)
    with pytest.raises(ValueError):
        _review(frames)


def test_luma_crop_duplicates_are_not_independent_even_with_changed_background():
    frames = _window()
    frames[1] = frames[0].copy()
    frames[1][0, 0] = 29
    with pytest.raises(ValueError, match="identical"):
        _review(frames)


def test_one_sided_window_cannot_qualify_even_if_the_remaining_arc_is_sharp():
    mask = X > CENTER[0]
    frames = _window()
    for i, frame in enumerate(frames):
        frame[:] = np.where(np.hypot(X - CENTER[0], Y - CENTER[1]) <= RADIUS, 165 + i, 28)
        frame[mask] = 220
    with pytest.raises(ValueError, match="distributed"):
        _review(frames, (mask,) * 4)


def test_stationary_rim_cannot_use_identical_sampled_edges_with_unique_roi_corners():
    disk = np.hypot(X - CENTER[0], Y - CENTER[1]) <= RADIUS
    frames = [np.where(disk, 165, 28).astype(np.uint8) for _ in range(3)]
    for index, frame in enumerate(frames):
        frame[CENTER[1] + 30, CENTER[0] + 30] = 30 + index
    with pytest.raises(ValueError, match="identical contributing rim pixels"):
        _review(frames, masks=None)
