"""Exercise automatic setup observations with arbitrarily spaced dots."""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.real_shot_setup_reference import detect_setup_reference


def _images(points):
    frames = []
    for shift in range(3):
        image = np.zeros((120, 160), dtype=np.uint8)
        for x, y in points:
            cv.circle(image, (x + shift, y), 2, 255, -1)
        frames.append(image)
    return frames


@pytest.mark.parametrize("count", (4, 5))
def test_automatic_count_spacing_and_stable_observed_reference(count):
    points = [(45, 37), (100, 39), (46, 70), (104, 76), (76, 29)][:count]
    report = detect_setup_reference(_images(points), 100)
    assert report["count"] == count
    assert {tuple(row) for row in report["reference_px"]} == set(points)
    assert len(report["distances"]) == count * (count - 1) // 2
    assert len(report["angles"]) == count * (count - 1) * (count - 2) // 2
    assert report["max_consistency_rms_px"] == pytest.approx(0)
    assert not report["physically_validated"]


def test_rejects_duplicate_and_unstable_constellations():
    frames = _images([(45, 37), (100, 39), (46, 70), (104, 76), (76, 29)])
    with pytest.raises(ValueError, match="distinct"):
        detect_setup_reference([frames[0], frames[0], frames[1]], 100)
    cv.circle(frames[-1], (68, 61), 2, 255, -1)
    with pytest.raises(ValueError, match="found 6"):
        detect_setup_reference(frames, 100)


def test_scale_projects_steady_dots_within_measured_checkerboard_footprint():
    import json
    from hashlib import sha256
    from io import BytesIO

    from openflight.camera.real_shot_setup_reference import setup_reference_from_recording

    width, height = 160, 120
    board = np.full((height, width), 230, np.uint8)
    for x in range(9):
        for y in range(7):
            if (x + y) % 2 == 0:
                board[18 + 12*y:30 + 12*y, 22 + 12*x:34 + 12*x] = 15
    frames = [board, *_images([(45, 37), (100, 39), (46, 70), (104, 76)])]
    payloads = [f.tobytes() for f in frames]
    mode = {"width": width, "height": height, "pixel_format": "GRAY8"}
    manifest = {
        "mode": mode, "identity": {"opened": "test fixture"},
        "frames": [
            {"index": i, "offset": i * len(p), "size": len(p), "sha256": sha256(p).hexdigest()}
            for i, p in enumerate(payloads)
        ],
    }
    candidate = {
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "camera_identity": "test fixture", "mode": mode,
        "board": {"columns": 8, "rows": 6, "square_size_mm": 12},
        "optics": {"camera_matrix": [[120, 0, 80], [0, 120, 60], [0, 0, 1]],
                   "distortion": [0]*5, "fit_rms_px": 0.1, "held_out_rms_px": [0.1]*3},
    }
    report = setup_reference_from_recording(
        BytesIO(b"".join(payloads)), manifest,
        {"index": 2, "scale_board_index": 0, "scale_calibration_json": json.dumps(candidate),
         "reference_is_coplanar": True},
    )
    scale = report["planar_scale"]
    assert scale["validation_rms_mm"] < 0.2
    assert scale["marker_distances_mm"]
    assert not scale["face_origin_known"] and not scale["physically_validated"]


def test_ball_satellite_is_not_counted_as_a_fifth_club_dot():
    frames = _images([(45, 37), (100, 39), (46, 70), (104, 76)])
    for image in frames:
        cv.circle(image, (122, 85), 9, 255, -1)
        cv.circle(image, (134, 85), 2, 255, -1)
    report = detect_setup_reference(frames, 100)
    assert report["count"] == 4
