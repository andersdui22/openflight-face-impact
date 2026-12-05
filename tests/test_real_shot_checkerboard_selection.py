"""Automatic checkerboard selection exercises exact synthetic recording payloads."""

from hashlib import sha256
from io import BytesIO

import numpy as np
import pytest
import test_checkerboard_calibration as reference

from openflight.camera.checkerboard_calibration import calibrate_checkerboard
from openflight.camera.real_shot_checkerboard_selection import suggest_recording_checkerboard_views

board_views = reference.board_views
render_board = reference.render_board


def _record(images, *, native=False):
    height, width = images[0].shape
    mode = {"pixel_format": "GRAY8", "height": height, "width": width}
    if native:
        mode.update(pixel_format="NV12", format=2, numerator=30, denominator=1)
    stream = BytesIO()
    frames = []
    for index, image in enumerate(images):
        payload = image.tobytes()
        if native:
            # Distinct chroma cannot turn duplicated luma into distinct calibration views.
            payload += bytes([index % 256]) * (width * height // 2)
        frames.append({
            "index": index * 2 + 5, "sha256": sha256(payload).hexdigest(),
            "offset": stream.tell(), "size": len(payload),
        })
        stream.write(payload)
    return stream, {"mode": mode, "frames": frames}


def test_selects_independent_and_reproducible_fit_and_held_out_views(board_views):
    stream, manifest = _record(board_views)
    expected = suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)
    assert len(expected.fit_frame_indexes) == 10
    assert len(expected.validation_frame_indexes) == 3
    assert not set(expected.fit_frame_indexes) & set(expected.validation_frame_indexes)
    assert expected.fit_scale_ratio > 1.15
    assert expected.fit_perspective_span > 0.035
    assert expected.distinct_projection_count == 13
    assert not expected.physically_validated
    manifest["frames"].reverse()
    assert suggest_recording_checkerboard_views(stream, manifest, reference.BOARD) == expected
    to_image = {2 * index + 5: image for index, image in enumerate(board_views)}
    optics = calibrate_checkerboard(
        reference.BOARD,
        [to_image[index] for index in expected.fit_frame_indexes],
        [to_image[index] for index in expected.validation_frame_indexes],
        max_validation_rms_px=1.0,
    )
    assert max(optics.validation_rms_px) < 1.0


def test_only_reads_bounded_evenly_sampled_payloads(board_views):
    images = [image for view in board_views for image in (view, view.copy())][:-1]
    stream, manifest = _record(images)
    skipped = manifest["frames"][1]
    stream.seek(skipped["offset"])
    stream.write(b"BAD")
    result = suggest_recording_checkerboard_views(stream, manifest, reference.BOARD, max_samples=13)
    assert result.sampled_frame_count == 13
    assert skipped["index"] not in result.fit_frame_indexes + result.validation_frame_indexes
    with pytest.raises(ValueError, match="SHA-256"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD, max_samples=14)


def test_deduplicates_distinct_nv12_payloads_containing_identical_luminance(board_views):
    stream, manifest = _record([board_views[0]] * 14, native=True)
    assert len({frame["sha256"] for frame in manifest["frames"]}) == 14
    with pytest.raises(ValueError, match="Only 1 geometrically distinct"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)


def test_rejects_near_identical_projected_boards_even_when_rasters_differ(board_views):
    variants = []
    for index in range(13):
        view = board_views[0].copy()
        view[:2, :2] = index
        variants.append(view)
    stream, manifest = _record(variants)
    with pytest.raises(ValueError, match="Only 1 geometrically distinct"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)


def test_rejects_no_visible_checkerboards(board_views):
    stream, manifest = _record([np.full_like(board_views[0], 150)] * 13)
    with pytest.raises(ValueError, match="Only 0 geometrically distinct"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)


def test_rejects_frontoparallel_motion_without_tilt(render_board):
    images = [
        render_board((0.0, 0.0, 0.0), (-215 + (index % 4) * 67, -110 + index * 9, 505 + 18 * index))
        for index in range(15)
    ]
    stream, manifest = _record(images)
    with pytest.raises(ValueError, match="more variation in size and perspective"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)


def test_requires_enough_frames_and_valid_sample_limits(board_views):
    stream, manifest = _record(board_views[:12])
    with pytest.raises(ValueError, match="fewer than 13"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)
    with pytest.raises(ValueError, match="sampling budget"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD, max_samples=200)


def test_automatic_recording_fit_retains_independent_views_and_candidate_hash(board_views):
    import json

    from openflight.camera.real_shot_calibration import fit_recording_calibration

    stream, manifest = _record(board_views, native=True)
    manifest.update(
        id="synthetic-optics-recording",
        source="native_camera_diagnostic",
        identity={"opened": "synthetic-device", "selected": "synthetic-device",
                  "status": "handle_match", "backend": "media_foundation"},
    )
    board = reference.BOARD
    data = {"columns": board.columns, "rows": board.rows, "square_size_mm": board.square_size_mm,
            "auto_select_views": True}
    result = fit_recording_calibration(stream, manifest, data)
    digest = result.pop("candidate_sha256")
    serialized = json.dumps(result, sort_keys=True, allow_nan=False, separators=(",", ":"))
    assert sha256(serialized.encode()).hexdigest() == digest
    assert len(result["fit_images"]) == 10 and len(result["validation_images"]) == 3
    assert not {row["sha256"] for row in result["fit_images"]} & {
        row["sha256"] for row in result["validation_images"]}
    assert max(result["optics"]["held_out_rms_px"]) < 1 and not result["physically_validated"]
    assert result["view_selection"]["physically_validated"] is False
    with pytest.raises(ValueError, match="not both"):
        fit_recording_calibration(stream, manifest, {**data, "fit_frames": [0]})
