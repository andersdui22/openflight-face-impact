"""Use the native raster checkerboard pipeline on known virtual ground geometry."""

from hashlib import sha256
from io import BytesIO
from json import dumps

import cv2 as cv
import numpy as np
import pytest
from test_checkerboard_calibration import BOARD, DISTORTION, MATRIX, SIZE, checkerboard_renderer

from openflight.camera.checkerboard_calibration import CheckerboardCalibration
from openflight.camera.real_shot_board_annotation import assist_recording_board_annotation
from openflight.camera.recorded_ground_board_plane import (
    _fit_board_optical_plane,
    review_recorded_ground_board_plane,
)

# pylint: disable=no-member,protected-access

_RVEC = np.array([-.28, .40, -.10])
_TVEC = np.array([-89., -83., 425.])


@pytest.fixture(scope="module")
def original():
    image = checkerboard_renderer()(_RVEC, _TVEC)
    payload = image.tobytes() + bytes([128]) * (image.size // 2)
    digest = sha256(payload).hexdigest()
    mode = dict(width=SIZE[0], height=SIZE[1], pixel_format="NV12", numerator=210,
                denominator=1, format=2)
    manifest = {
        "id": "synthetic-flat-board", "mode": mode, "state": "complete",
        "identity": {"opened": "test-camera"},
        "frames": [{"index": 5, "offset": 0, "size": len(payload), "sha256": digest}],
    }
    candidate = {
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "recording_id": "separate-optics", "camera_identity": "test-camera", "mode": mode,
        "board": {"columns": BOARD.columns, "rows": BOARD.rows, "square_size_mm": BOARD.square_size_mm},
        "optics": {"camera_matrix": MATRIX.tolist(), "distortion": DISTORTION.tolist(),
                   "fit_rms_px": .1, "held_out_rms_px": [.2, .14, .16]},
    }
    data = {"surface_and_target_confirmed": True, "board_surface_offset_mm": 4.0,
            "index": 5, "frame_sha256": digest, "optics_candidate_json": dumps(candidate)}
    rotation = cv.Rodrigues(_RVEC)[0]
    corners = BOARD.object_points().astype(float)
    expected_origin = corners[-BOARD.columns]
    projected = cv.projectPoints(
        np.array([expected_origin, corners[-1]]), _RVEC, _TVEC, MATRIX, DISTORTION,
    )[0].reshape(-1, 2)
    alternatives = assist_recording_board_annotation(BytesIO(payload), manifest, data)["board_choices"]
    [choice] = [
        index for index, row in enumerate(alternatives)
        if np.allclose([row["origin_px"], row["positive_x_corner_px"]], projected, atol=1.5)
    ]
    data["orientation_choice"] = choice
    return payload, manifest, data, rotation, expected_origin


def test_ground_plane_preserves_target_axis_held_out_corners_and_measured_offset(original):
    raw, manifest, data, rotation, local_origin = original
    result = review_recorded_ground_board_plane(BytesIO(raw), manifest, data)
    uncorrected = review_recorded_ground_board_plane(
        BytesIO(raw), manifest, {**data, "board_surface_offset_mm": 0}
    )
    outward = -rotation[:, 2]
    true_plane_origin = rotation @ local_origin + _TVEC - 4.0 * outward
    np.testing.assert_allclose(result.origin_camera_mm, true_plane_origin, atol=2)
    np.testing.assert_allclose(result.outward_normal_camera, outward, atol=.015)
    np.testing.assert_allclose(result.target_forward_camera, rotation[:, 0], atol=.015)
    np.testing.assert_allclose(
        np.asarray(result.origin_camera_mm) - np.asarray(uncorrected.origin_camera_mm),
        -4.0 * np.asarray(result.outward_normal_camera), atol=1e-8,
    )
    assert result.frame_sha256 == sha256(raw).hexdigest()
    assert result.held_out_max_px < 1 and result.held_out_rms_px < 0.6
    assert not result.physically_validated


@pytest.mark.parametrize(("changes", "message"), (
    ({"surface_and_target_confirmed": False}, "lies flat"),
    ({"board_surface_offset_mm": True}, "measured offset"),
    ({"board_surface_offset_mm": -2}, "measured offset"),
    ({"frame_sha256": "bad"}, "verified original frame hash"),
    ({"orientation_choice": 44}, "confirmed board orientation"),
))
def test_requires_independent_surface_orientation_and_provenance(original, changes, message):
    raw, manifest, data, _, _ = original
    with pytest.raises(ValueError, match=message):
        review_recorded_ground_board_plane(BytesIO(raw), manifest, {**data, **changes})


def test_held_out_corner_cannot_pull_the_fitted_board_plane():
    original_rotation = cv.Rodrigues(_RVEC)[0]
    rv = cv.Rodrigues(original_rotation @ np.diag([1, -1, -1]))[0]
    corners = BOARD.object_points().astype(float)
    translation = _TVEC + original_rotation @ corners[-BOARD.columns]
    pixels = cv.projectPoints(corners, rv, translation, MATRIX, DISTORTION)[0].reshape(-1, 2)
    pixels[1] += [4, -5]  # held out by the deterministic checker parity
    calibration = CheckerboardCalibration(SIZE, MATRIX, DISTORTION, .1, (.2, .14, .16))
    with pytest.raises(ValueError, match="Held-out board corners"):
        _fit_board_optical_plane(BOARD, calibration, pixels)


def test_recovered_recording_cannot_supply_a_new_ground_plane(original):
    raw, manifest, data, _, _ = original
    with pytest.raises(ValueError, match="completed original recording"):
        review_recorded_ground_board_plane(BytesIO(raw), {**manifest, "state": "partial"}, data)


def test_route_uses_authorized_local_original_and_does_not_save(original, tmp_path, monkeypatch):
    from openflight.camera import continuous_recording_routes as routes

    raw, manifest, data, _, _ = original
    path = tmp_path / "synthetic-recording"
    path.mkdir()
    (path / "frames.bin").write_bytes(raw)
    manifest = {**manifest, "source": "native_camera_diagnostic"}
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(routes, "_select", lambda _, __: path)
    monkeypatch.setattr(routes, "_load_index", lambda _: manifest)
    inputs = {**data, "id": manifest["id"]}
    action = "continuous-ground-board-plane"
    assert routes.recording_action(action, None, inputs, physical_authorized=False)[1] == 403
    result = routes.recording_action(action, None, inputs, physical_authorized=True)
    assert result["frame_sha256"] == data["frame_sha256"]
    assert not result["archived"] and not result["physically_validated"]
    assert {file.name for file in path.iterdir()} == {"frames.bin"}
    assert (path / "frames.bin").read_bytes() == raw


def _repeatability_inputs(original, *, duplicate_board=False, moved=False):
    raw, manifest, data, _, _ = original
    pixels = np.frombuffer(raw, np.uint8)[:SIZE[0] * SIZE[1]].reshape(SIZE[1], SIZE[0])
    payloads = [raw]
    frames = list(manifest["frames"])
    for step in (1, 2):
        image = pixels.copy()
        if duplicate_board:
            image[0, 0] = 45 + step
        elif moved and step == 1:
            image = checkerboard_renderer()(_RVEC, _TVEC + [8., 0., 0.])
        else:
            image = np.clip(image.astype(np.int16) + step * 3, 0, 255).astype(np.uint8)
        payload = image.tobytes() + bytes([128]) * (image.size // 2)
        frames.append({
            "index": 5 + step, "offset": sum(map(len, payloads)), "size": len(payload),
            "sha256": sha256(payload).hexdigest(),
        })
        payloads.append(payload)
    return BytesIO(b"".join(payloads)), {**manifest, "frames": frames}, {
        **data, "reference_unchanged_confirmed": True,
    }


def test_ground_reference_reuses_board_axes_on_two_distinct_originals(original):
    from openflight.camera.recorded_ground_board_plane import review_ground_board_repeatability

    stream, manifest, data = _repeatability_inputs(original)
    result = review_ground_board_repeatability(stream, manifest, data)
    assert result.frame_indexes == (5, 6, 7)
    assert result.payload_sha256 == tuple(frame["sha256"] for frame in manifest["frames"])
    assert result.max_target_change_deg < .3
    assert result.max_normal_change_deg < .3
    assert result.max_plane_shift_mm < 1.
    assert result.physically_validated is False


@pytest.mark.parametrize(("problem", "reason"), (
    ("duplicate_board", "two independent"),
    ("moved", "board reference moved"),
    ("unconfirmed", "unchanged"),
))
def test_reference_repeatability_never_assumes_aliased_or_changed_originals(original, problem, reason):
    from openflight.camera.recorded_ground_board_plane import review_ground_board_repeatability

    stream, manifest, data = _repeatability_inputs(
        original, duplicate_board=problem == "duplicate_board", moved=problem == "moved",
    )
    if problem == "unconfirmed":
        data["reference_unchanged_confirmed"] = False
    with pytest.raises(ValueError, match=reason):
        review_ground_board_repeatability(stream, manifest, data)


def test_repeatability_route_retains_originals_and_does_not_save(original, tmp_path, monkeypatch):
    from openflight.camera import continuous_recording_routes as routes

    stream, manifest, data = _repeatability_inputs(original)
    raw = stream.getvalue()
    (tmp_path / "frames.bin").write_bytes(raw)
    manifest["source"] = "native_camera_diagnostic"
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(routes, "_select", lambda _, __: tmp_path)
    monkeypatch.setattr(routes, "_load_index", lambda _: manifest)
    inputs = {**data, "id": manifest["id"], "operation": "repeatability"}
    action = "continuous-ground-board-plane"
    assert routes.recording_action(action, None, inputs, physical_authorized=False)[1] == 403
    result, status, headers = routes.recording_action(action, None, inputs, physical_authorized=True)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    assert result["schema"] == "openflight-ground-board-repeatability-v1"
    assert result["frame_indexes"] == (5, 6, 7)
    assert result["archived"] is result["physically_validated"] is False
    assert {file.name for file in tmp_path.iterdir()} == {"frames.bin"}
    assert (tmp_path / "frames.bin").read_bytes() == raw
