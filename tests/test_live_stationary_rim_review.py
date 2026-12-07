"""Provenance and abstention for stationary address reviews."""

from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pytest
from test_multiframe_optical_rim import CENTER, RADIUS, X, Y
from test_real_shot_live_metric import _native_sample

from openflight.camera.live_stationary_rim_review import review_native_stationary_address

# pylint: disable=protected-access


def _window():
    frames, tracks = [], []
    for index in range(5, 10):
        disk = np.hypot(X - CENTER[0], Y - CENTER[1]) <= RADIUS
        image = np.where(disk, 162 + index, 28).astype(np.uint8)
        frames.append((index, SimpleNamespace(
            image=image, driver_sample=_native_sample(index + 200),
        ), False))
        tracks.append({
            "index": index, "ball": {"x": CENTER[0], "y": CENTER[1], "radius": RADIUS},
            "duplicate": False, "ball_source": "configured",
        })
    shot = {
        "departure_bracket_indexes": [8, 9], "lock_frame_index": 5,
        "ball_lock_px": list(CENTER), "ball_lock_radius_px": RADIUS,
    }
    return frames, {"frames": tracks}, shot


def _review(*window):
    return review_native_stationary_address(*window, thresholds=(75, 110, 142), clip_level=250)


def test_review_binds_pixels_to_original_frames_strictly_before_contact_endpoints():
    window = _window()
    result = _review(*window)
    assert result.frame_indexes == (5, 6, 7)
    assert result.delivery_sequences == (205, 206, 207)
    assert result.original_luma_sha256 == tuple(
        sha256(frame.image.tobytes()).hexdigest() for _, frame, _ in window[0][:3]
    )
    assert result.rim.fitted_center_xy_px == pytest.approx(CENTER, abs=1)
    assert result.rim.fitted_radius_px == pytest.approx(RADIUS, abs=1)
    assert result.rim.physically_validated is False
    for _, frame, _ in window[0][3:]:
        frame.image.fill(0)
    assert _review(*window) == result


@pytest.mark.parametrize("problem,reason", [
    ("gap", "consecutive"),
    ("discontinuity", "uninterrupted"),
    ("repeat", "distinct"),
    ("equal_crop", "identical"),
    ("moving_track", "stationary"),
    ("missing_edge", "gap"),
    ("recent_lock", "three"),
    ("missing_track", "localized"),
])
def test_review_abstains_instead_of_skipping_or_filling_input(problem, reason):
    frames, report, shot = _window()
    if problem == "gap":
        frames[1][1].driver_sample = _native_sample(210)
    elif problem == "discontinuity":
        frames[1][1].driver_sample = _native_sample(206, discontinuity=True)
    elif problem == "repeat":
        index, frame, _ = frames[1]
        frames[1] = (index, frame, True)
    elif problem == "equal_crop":
        frames[1][1].image = frames[0][1].image.copy()
        frames[1][1].image[0, 0] = 50
    elif problem == "moving_track":
        report["frames"][1]["ball"]["x"] += 4
    elif problem == "missing_edge":
        frames[1][1].image[:, :CENTER[0]] = 28
    elif problem == "recent_lock":
        shot["lock_frame_index"] = 6
    elif problem == "missing_track":
        report["frames"].pop(1)
    with pytest.raises(ValueError, match=reason):
        _review(frames, report, shot)


def test_automatic_common_contrast_is_review_only_and_attached_separately():
    from openflight.camera.live_contact_evidence_summary import add_withheld_native_address_review

    frames, report, shot = _window()
    summary = {"endpoints": [{"frame_index": 8}, {"frame_index": 9}]}
    add_withheld_native_address_review(summary, frames, report, shot)
    review = summary["stationary_address_optical_review"]
    assert review["status"] == "stationary_candidate_requires_review"
    assert review["frame_indexes"] == [5, 6, 7]
    assert review["native_delivery_sequences"] == [205, 206, 207]
    assert review["supported_sectors"] >= 20
    assert summary["endpoints"] == [{"frame_index": 8}, {"frame_index": 9}]
    assert "x_mm" not in review and "sensor_exposure_time" not in review


def test_native_summary_reports_an_unexplained_address_problem_without_advancing_measurement():
    from openflight.camera.live_contact_evidence_summary import add_withheld_native_address_review

    frames, report, shot = _window()
    frames[1][1].image = np.where(frames[1][1].image > 28, 230, 160).astype(np.uint8)
    summary = {"endpoints": [{"frame_index": 8}, {"frame_index": 9}]}
    add_withheld_native_address_review(summary, frames, report, shot)
    review = summary["stationary_address_optical_review"]
    assert review == {"status": "withheld", "reason": "Stationary originals do not share reliable optical contrast levels"}
    assert summary["endpoints"] == [{"frame_index": 8}, {"frame_index": 9}]


def _earlier_window():
    rows, report, shot = _window()
    for i in (4, 3):
        frame = SimpleNamespace(
            image=rows[0][1].image.copy(), driver_sample=_native_sample(i + 200),
        )
        frame.image[frame.image > 28] = 155 + i
        rows.insert(0, (i, frame, False))
        report["frames"].insert(0, {**report["frames"][0], "index": i})
    shot["lock_frame_index"] = 3
    rows[4][1].image[:, :CENTER[0]] = 28
    return rows, report, shot


def test_replay_can_use_latest_earlier_optical_block_only_on_explicit_opt_in():
    rows, report, shot = _earlier_window()
    with pytest.raises(ValueError, match="rim gap"):
        _review(rows, report, shot)
    review = review_native_stationary_address(
        rows, report, shot, allow_earlier=True, thresholds=(75, 110, 142),
    )
    assert review.frame_indexes == (4, 5, 6)
    assert review.delivery_sequences == (204, 205, 206)
    assert all(sha256(frame.image.tobytes()).hexdigest() in review.original_luma_sha256
               for index, frame, _ in rows if index in review.frame_indexes)
    assert not review.rim.physically_validated


@pytest.mark.parametrize("failure", ["moving", "missing", "repeat", "delivery"])
def test_address_fallback_never_bypasses_missing_or_moving_bridge(failure):
    rows, report, shot = _earlier_window()
    if failure == "moving":
        report["frames"][4]["ball"] = {"x": CENTER[0] + 8, "y": CENTER[1], "radius": RADIUS}
    elif failure == "missing":
        rows.pop(4)
    elif failure == "repeat":
        index, frame, _ = rows[4]
        rows[4] = index, frame, True
    else:
        rows[4][1].driver_sample = _native_sample(207, discontinuity=True)
    with pytest.raises(ValueError, match="No earlier stationary block qualified"):
        review_native_stationary_address(rows, report, shot, allow_earlier=True, thresholds=(75, 110, 142))


def test_repeated_last_stationary_raster_cannot_validate_an_earlier_address_original():
    rows, report, shot = _window()
    rows[3][1].image = rows[0][1].image.copy()
    # Flags still say distinct and deliveries are consecutive.
    with pytest.raises(ValueError, match="Address and departure originals share identical luminance"):
        _review(rows, report, shot)


def test_earlier_address_fallback_cannot_cross_unflagged_bridge_repeat():
    rows, report, shot = _earlier_window()
    # Force the nearest block to fail its rim check as before, and the last
    # stationary frame to have the exact same raster as a checked bridge frame.
    rows[5][1].image = rows[4][1].image.copy()
    with pytest.raises(ValueError, match="No earlier stationary block qualified"):
        review_native_stationary_address(
            rows, report, shot, allow_earlier=True, thresholds=(75, 110, 142),
        )
