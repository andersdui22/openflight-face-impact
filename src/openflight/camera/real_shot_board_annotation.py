"""Find checkerboard corners in an exact, hash-verified saved frame.

OpenCV finds a lattice, not the physical board origin or axis directions.
Return all consistent orderings and require the operator to identify the
same physical origin and axis in every view. No marker identities are inferred.
"""

from hashlib import sha256

import cv2 as cv
import numpy as np

from .continuous_recording import read_payload
from .real_shot_multiview_calibration import _club_recording_candidate
from .recording_observations import decode_recorded_luma

# OpenCV members are supplied by the native extension.
# pylint: disable=no-member


def _orientation_choices(points, columns, rows):
    grid = points.reshape(rows, columns, 2)
    grids = (grid, grid.transpose(1, 0, 2)) if columns == rows else (grid,)
    choices = []
    for axis_grid in grids:
        for y_step in (1, -1):
            for x_step in (1, -1):
                order = axis_grid[::y_step, ::x_step]
                choices.append({
                    "board_pixels_px": order.reshape(-1, 2).tolist(),
                    "origin_px": order[0, 0].tolist(),
                    "positive_x_corner_px": order[0, -1].tolist(),
                    "positive_y_corner_px": order[-1, 0].tolist(),
                })
    return choices


def assist_recording_board_annotation(stream, manifest, data):
    """Suggest observed board coordinates without selecting their physical order."""
    index = data.get("index")
    if not isinstance(index, int) or isinstance(index, bool):
        raise ValueError("Choose an existing frame index in the open recording")
    frame = next((entry for entry in manifest["frames"] if entry["index"] == index), None)
    if frame is None:
        raise ValueError("Choose an existing frame index in the open recording")

    board, calibration = _club_recording_candidate(data, manifest)
    width, height = calibration.image_size
    if not 80 <= width <= 1920 or not 80 <= height <= 1200:
        raise ValueError("Board annotation requires frames between 80×80 and 1920×1200")
    payload = read_payload(stream, frame)
    try:
        grayscale = decode_recorded_luma(payload, manifest["mode"])
        found, corners = cv.findChessboardCornersSB(grayscale, (board.columns, board.rows))
    except cv.error as error:
        raise ValueError("Could not detect a complete checkerboard in this frame") from error
    if not found or corners is None:
        raise ValueError("No complete checkerboard in the chosen frame")
    points = corners.reshape(-1, 2)
    if (
        len(points) != board.columns * board.rows
        or not np.isfinite(points).all()
        or np.any(points < 0)
        or np.any(points >= (width, height))
        or len(np.unique(points, axis=0)) != len(points)
    ):
        raise ValueError("Checkerboard detection did not return valid distinct corners")
    orientations = _orientation_choices(points, board.columns, board.rows)
    if data.get("require_marker_board_pose") is True:
        from .real_shot_multiview_calibration import (  # pylint: disable=import-outside-toplevel
            RECORDED_MAX_BOARD_RMS_PX,
            RECORDED_MIN_RAY_ANGLE_DEG,
            _checked_board_pose,
            _Evidence,
        )

        objects = np.ascontiguousarray(board.object_points(), dtype=np.float64)
        evidence = _Evidence(calibration, board, RECORDED_MAX_BOARD_RMS_PX, 2., RECORDED_MIN_RAY_ANGLE_DEG)
        for choice in orientations:
            _checked_board_pose(cv, objects, np.asarray(choice["board_pixels_px"]), evidence, view_id=index)
    expected_order = data.get("ordered_board_pixels_sha256")
    matched = []
    if expected_order is not None:
        matched = [number for number, choice in enumerate(orientations) if sha256(
            np.asarray(choice["board_pixels_px"], dtype="<f8").tobytes(order="C")
        ).hexdigest() == expected_order]
        if len(matched) != 1:
            raise ValueError(f"Frame {index}: saved checkerboard orientation does not match the original image")
    return {
        "index": index,
        "frame_sha256": frame["sha256"],
        "original_luma_sha256": sha256(grayscale.tobytes()).hexdigest(),
        "image_size": [width, height],
        "board_choices": orientations,
        **({"matched_board_orientation": matched[0]} if matched else {}),
        "requires_orientation_confirmation": True,
    }
