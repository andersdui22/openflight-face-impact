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


@pytest.mark.parametrize("count", (4, 5))
def test_live_setup_uses_distinct_buffered_images_without_arming_or_recording(count):
    from openflight.camera.real_shot_setup_reference import live_setup_reference
    from openflight.camera.triggered_buffer import CameraFrame, TriggeredFrameBuffer

    points = [(45, 37), (100, 39), (46, 70), (104, 76), (76, 29)][:count]
    ring = TriggeredFrameBuffer(3, 3, capacity=20)
    images = _images(points)
    for index, image in enumerate([*images, images[-1]]):
        ring.add_frame(CameraFrame(image, index, index, 0, 0))
    before = ring.session_id
    expected = [[x, y] for x, y in points]
    report = live_setup_reference(ring.recent_setup_frames(), {
        "profiles": [{"reference_px": expected}, {"reference_px": [[x + (3 * i), y] for i, (x, y) in enumerate(points)]}],
    })
    assert report["count"] == count
    assert report["recognition"]["profile_index"] == 0
    assert not report["physically_validated"]
    assert ring.session_id == before and not ring.capture_busy and ring.pop_capture() is None


def test_repeated_or_discontinuous_live_frames_never_supply_missing_setup_observations():
    from openflight.camera.real_shot_setup_reference import live_setup_reference
    from openflight.camera.triggered_buffer import CameraFrame

    points = [(45, 37), (100, 39), (46, 70), (104, 76)]
    images = _images(points)
    old = CameraFrame(images[0], 0, 0, 0, 0)
    cut = CameraFrame(images[1], 1, 1, 0, 0, driver_sample={"discontinuity": True})
    newest = CameraFrame(images[2], 2, 2, 0, 0)
    with pytest.raises(ValueError, match="distinct"):
        live_setup_reference((old, cut, newest), {})
    with pytest.raises(ValueError, match="distinct"):
        live_setup_reference((old, old, old), {})
    no_gap = CameraFrame(images[1], 1, 1, 0, 0, driver_sample={"delivery_sequence": 10})
    after_gap = CameraFrame(images[2], 2, 2, 0, 0, driver_sample={"delivery_sequence": 13})
    with pytest.raises(ValueError, match="distinct"):
        live_setup_reference((old, no_gap, after_gap), {})


@pytest.mark.parametrize("with_third_original", (False, True))
def test_replay_setup_looks_past_repeated_luma_with_different_chroma(with_third_original):
    from hashlib import sha256
    from io import BytesIO

    from openflight.camera.real_shot_setup_reference import setup_reference_from_recording

    points = [(45, 37), (100, 39), (46, 70), (104, 76), (76, 29)]
    first, second, third = _images(points)
    rasters = [first, first, second, third if with_third_original else second]
    payloads = [image.tobytes() + bytes([124 + i]) * (image.size // 2) for i, image in enumerate(rasters)]
    manifest = {
        "mode": {"width": 160, "height": 120, "pixel_format": "NV12", "format": 2, "numerator": 210, "denominator": 1},
        "frames": [
            {"index": i, "offset": i * len(p), "size": len(p), "sha256": sha256(p).hexdigest()}
            for i, p in enumerate(payloads)
        ],
    }
    stream = BytesIO(b"".join(payloads))
    if not with_third_original:
        with pytest.raises(ValueError, match="three distinct"):
            setup_reference_from_recording(stream, manifest, {"index": 1})
    else:
        result = setup_reference_from_recording(stream, manifest, {"index": 1})
        assert result["count"] == 5
        assert result["frame_indexes"] == [1, 2, 3]
        assert result["frame_sha256"] == [manifest["frames"][i]["sha256"] for i in [1, 2, 3]]
        assert not result["physically_validated"]


@pytest.mark.parametrize("count", (0, 4, 5, 6))
def test_preview_coordinates_match_the_same_image_without_claiming_identity(count):
    from base64 import b64decode

    from openflight.camera.real_shot_setup_reference import setup_preview
    from openflight.camera.triggered_buffer import CameraFrame

    points = [(45, 37), (100, 39), (46, 70), (104, 76), (76, 29), (68, 61)][:count]
    image = _images(points)[1]
    result = setup_preview(CameraFrame(image, 1, 1, 0, 0), {})
    assert (result["width"], result["height"], result["count"]) == (160, 120, count)
    assert {(p["x"], p["y"]) for p in result["points"]} == {(x+1, y) for x, y in points}
    displayed = cv.imdecode(np.frombuffer(b64decode(result["jpeg_base64"]), np.uint8), cv.IMREAD_GRAYSCALE)
    assert displayed.shape == image.shape
    assert all(displayed[y, x+1] > 220 for x, y in points)
    assert "reference_px" not in result


def test_live_setup_does_not_switch_club_from_a_plausible_fifth_reflection():
    from openflight.camera.real_shot_setup_reference import live_setup_reference
    from openflight.camera.triggered_buffer import CameraFrame

    points = [(45, 37), (100, 39), (46, 70), (104, 76), (76, 29)]
    frames = [CameraFrame(image, i, i, 0, 0) for i, image in enumerate(_images(points))]
    report = live_setup_reference(frames, {
        "profiles": [
            {"reference_px": [[x, y] for x, y in points[:4]]},
            {"reference_px": [[x, y] for x, y in points]},
        ],
    })
    assert report["count"] == 5
    assert report["recognition"] is None


@pytest.mark.parametrize("sequences", [(100, None, 104), (None, 102, 103), (100, 101, None)])
def test_setup_does_not_cross_between_native_and_missing_delivery_metadata(sequences):
    from openflight.camera.real_shot_setup_reference import live_setup_reference
    from openflight.camera.triggered_buffer import CameraFrame

    points = [(45, 37), (100, 39), (46, 70), (104, 76)]
    frames = [
        CameraFrame(image, i, i, 0, 0, driver_sample=None if sequence is None else {
            "delivery_sequence": sequence, "discontinuity": False,
        })
        for i, (image, sequence) in enumerate(zip(_images(points), sequences, strict=True))
    ]
    with pytest.raises(ValueError, match="distinct"):
        live_setup_reference(frames, {})


def test_setup_accepts_fresh_consecutive_views_after_old_metadata_discontinuity():
    from openflight.camera.real_shot_setup_reference import live_setup_reference
    from openflight.camera.triggered_buffer import CameraFrame

    images = _images([(45, 37), (100, 39), (46, 70), (104, 76)])
    frames = [
        CameraFrame(image, i + 1, i + 1, 0, 0, driver_sample={"delivery_sequence": 12 + i})
        for i, image in enumerate(images)
    ]
    assert live_setup_reference([CameraFrame(images[0], 0, 0, 0, 0), *frames], {})["count"] == 4


@pytest.mark.parametrize(("sequences", "discontinuity"), (
    ((24, 27, 28), None),
    ((None, 27, 28), None),
    ((26, 27, 28), 1),
))
def test_replay_reference_cannot_bridge_missing_native_delivery_evidence(sequences, discontinuity):
    from hashlib import sha256
    from io import BytesIO

    from openflight.camera.real_shot_setup_reference import setup_reference_from_recording

    frames, payloads = [], []
    for i, image in enumerate(_images([(45, 37), (100, 39), (46, 70), (104, 76)])):
        payload = image.tobytes() + bytes([128]) * (image.size // 2)
        sequence = sequences[i]
        frames.append({"index": i, "offset": i * len(payload), "size": len(payload),
                       "sha256": sha256(payload).hexdigest(),
                       "driver_sample": None if sequence is None else {
                           "provenance": "media_foundation_stream_sample",
                           "delivery_sequence": sequence, "discontinuity": i == discontinuity,
                       }})
        payloads.append(payload)
    mode = {"width": 160, "height": 120, "pixel_format": "NV12", "format": 2, "numerator": 210, "denominator": 1}
    with pytest.raises(ValueError, match="three distinct"):
        setup_reference_from_recording(BytesIO(b"".join(payloads)), {"mode": mode, "frames": frames}, {"index": 1})
    for i, frame in enumerate(frames):
        frame["driver_sample"] = {"provenance": "media_foundation_stream_sample",
                                  "delivery_sequence": 26 + i, "discontinuity": False}
    selected = setup_reference_from_recording(
        BytesIO(b"".join(payloads)), {"mode": mode, "frames": frames}, {"index": 1},
    )
    assert selected["frame_indexes"] == [1, 0, 2]
    assert selected["physically_validated"] is False
