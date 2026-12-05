"""Stationary optical ground reference tests with generated original NV12 frames."""

from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from json import dumps

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.recorded_ground_address_ball import (
    GroundBallReviewInputs,
    review_recorded_ground_address_ball,
)
from openflight.camera.recorded_ground_board_plane import GroundBoardPlaneReview

# pylint: disable=no-member


def _fixture(*, shifts=(0, 0, 0), levels=(155, 164, 174)):
    width, height = 260, 180
    mode = {"width": width, "height": height, "pixel_format": "NV12",
            "numerator": 210, "denominator": 1, "format": 2}
    optics = dumps({
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "recording_id": "separate optics", "camera_identity": "fixture",
        "mode": mode, "board": {"columns": 8, "rows": 6, "square_size_mm": 14.0},
        "optics": {"camera_matrix": [[450, 0, 118], [0, 450, 79], [0, 0, 1]],
                   "distortion": [0] * 5, "fit_rms_px": .1, "held_out_rms_px": [.2, .14, .16]},
    })
    plane = GroundBoardPlaneReview(
        "separate board", 0, "a" * 64, sha256(optics.encode()).hexdigest(),
        1, (0, 0, 450), (0, 0, -1), (1, 0, 0), 0.1, 0.2, 0.25, 4,
    )
    stream, entries = BytesIO(), []
    for index, (dx, level) in enumerate(zip(shifts, levels, strict=True)):
        image = np.full((height, width), 28, np.uint8)
        cv.circle(image, (118 + dx, 79), 24, level, -1)
        # Raw images differ outside the check even when the ball region has repeated.
        image[1, 1] = 60 + index
        payload = image.tobytes() + bytes([128 + index]) * (width * height // 2)
        entries.append({"index": index, "offset": stream.tell(),
                        "size": len(payload), "sha256": sha256(payload).hexdigest()})
        stream.write(payload)
    manifest = {"state": "complete", "id": "test-ball", "mode": mode,
                "identity": {"opened": "fixture"}, "frames": entries}
    inputs = GroundBallReviewInputs(
        optics, (0, 1, 2), tuple(entry["sha256"] for entry in entries), (118.0, 79.0),
        24.0, 21.3, 2.0, 2.0, 1.0, True, True,
    )
    return stream, manifest, plane, inputs


def test_address_range_remains_optically_supported_without_assuming_ball_sits_on_plane():
    stream, manifest, plane, inputs = _fixture()
    candidate = review_recorded_ground_address_ball(stream, manifest, plane, inputs)
    assert candidate.reference.stationary_ball_center_mm[:2] == pytest.approx((0, 0), abs=.5)
    assert candidate.reference.stationary_ball_center_mm[2] == pytest.approx(400, abs=10)
    assert candidate.ball_height_above_plane_mm > inputs.measured_ball_radius_mm + 12
    assert candidate.center_disagreement_mm < 1
    assert candidate.frame_indexes == inputs.frame_indexes
    assert candidate.frame_sha256 == inputs.frame_sha256
    assert not candidate.physically_validated


@pytest.mark.parametrize(("changes", "message"), (
    ({"stationary_ball_confirmed": False}, "unchanged fixed camera"),
    ({"unchanged_fixed_camera_confirmed": False}, "unchanged fixed camera"),
    ({"measured_ball_radius_mm": 0}, "measured ball radius"),
    ({"center_hint_xy_px": (True, 7)}, "original pixels"),
    ({"frame_indexes": (0, 0, 1)}, "distinct"),
    ({"frame_indexes": (0, 2, 1)}, "in order"),
    ({"frame_sha256": ("f" * 64, "a" * 64, "b" * 64)}, "match the original"),
))
def test_requires_distinct_and_physically_referenced_inputs(changes, message):
    stream, manifest, plane, data = _fixture()
    with pytest.raises(ValueError, match=message):
        review_recorded_ground_address_ball(stream, manifest, plane, replace(data, **changes))


@pytest.mark.parametrize(("changes", "message"), (
    ({"levels": (155, 155, 164)}, "same luminance"),
    ({"levels": (155, 35, 155)}, "contrast"),
    ({"shifts": (0, 4, 0)}, "disagree on the stationary"),
))
def test_never_uses_duplicate_low_contrast_or_moving_ball_as_stationary(changes, message):
    stream, manifest, plane, data = _fixture(**changes)
    with pytest.raises(ValueError, match=message):
        review_recorded_ground_address_ball(stream, manifest, plane, data)


def test_refuses_conflicting_plane_or_different_intrinsics_or_board_image():
    stream, manifest, plane, data = _fixture()
    for mutation, message in (
        ({"optics_candidate_file_sha256": "f" * 64}, "exact same optics"),
        ({"origin_camera_mm": (0, 0, 405)}, "conflicts"),
        ({"frame_sha256": data.frame_sha256[0]}, "separate from the board"),
    ):
        with pytest.raises(ValueError, match=message):
            review_recorded_ground_address_ball(stream, manifest, replace(plane, **mutation), data)
