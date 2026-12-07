"""Create generated NV12 inputs for the real guided replay browser test."""

import json
from hashlib import sha256

import cv2 as cv
import numpy as np
from test_checkerboard_calibration import (
    BOARD,
    DISTORTION,
    MATRIX,
    SIZE,
    checkerboard_renderer,
    checkerboard_views,
)
from test_real_shot_contact_evidence_draft import _curved_draft, _draft

# pylint: disable=no-member,protected-access

BOARD_ID = "1" * 32
SHOT_ID = "2" * 32
GROUND_BOARD_ID = "3" * 32
GROUND_ADDRESS_ID = "4" * 32
CAMERA = "synthetic-guided-replay"
MODE = {
    "width": SIZE[0], "height": SIZE[1], "pixel_format": "NV12",
    "numerator": 210, "denominator": 1, "format": 2,
}


def _write_recording(root, recording_id, images, *, delivery=False):
    path = root / recording_id
    path.mkdir(parents=True)
    metadata = {
        "id": recording_id,
        "schema": "openflight-continuous-v1",
        "source": "native_camera_diagnostic",
        "mode": MODE,
        "identity": {
            "status": "handle_match", "backend": "media_foundation",
            "opened": CAMERA, "selected": CAMERA,
        },
    }
    (path / "recording.json").write_text(json.dumps(metadata), encoding="utf-8")
    offset = 0
    uv = bytes([128]) * (SIZE[0] * SIZE[1] // 2)
    with (path / "frames.bin").open("wb") as payloads, (path / "frames.jsonl").open(
        "w", encoding="utf-8",
    ) as index:
        for i, image in enumerate(images):
            raw = image.tobytes() + uv
            payloads.write(raw)
            entry = {
                "index": i, "offset": offset, "size": len(raw),
                "sha256": sha256(raw).hexdigest(),
                "host_timestamp_ns": (i + 1) * 4_761_905, "driver_sample": None,
            }
            if delivery:
                entry["driver_sample"] = {"delivery_sequence": i + 1, "discontinuity": False}
            index.write(json.dumps(entry) + "\n")
            offset += len(raw)
    (path / "result.json").write_text(
        json.dumps({"state": "complete", "written": len(images)}), encoding="utf-8",
    )


def _reproject(points, original_matrix):
    normalized = cv.undistortPoints(
        np.asarray(points).reshape(-1, 1, 2), original_matrix, None,
    ).reshape(-1, 2)
    rays = np.column_stack((normalized, np.ones(len(normalized))))
    projected = cv.projectPoints(rays, np.zeros(3), np.zeros(3), MATRIX, DISTORTION)[0]
    return projected.reshape(-1, 2).tolist()


def make_guided_recordings(archive, family):
    """Seed exact independent optics and contact inputs; return the synthetic click oracle."""
    root = archive.with_suffix(".recordings")
    render_board = checkerboard_renderer()
    _write_recording(root, BOARD_ID, checkerboard_views(render_board))
    ground_rotation, ground_translation = (-.28, .40, -.10), (-89., -83., 425.)
    ground_board = render_board(ground_rotation, ground_translation)
    ground_images = [
        np.clip(ground_board.astype(np.int16) + delta, 0, 255).astype(np.uint8)
        for delta in (0, 3, 6)
    ]
    _write_recording(root, GROUND_BOARD_ID, ground_images)
    address_center = tuple(map(int, MATRIX[:2, 2]))
    address_radius = 37
    address = []
    for value in (155, 159, 159, 163, 163):
        image = np.full(SIZE[::-1], 28, np.uint8)
        cv.circle(image, address_center, address_radius, value, -1)
        address.append(image)
    _write_recording(root, GROUND_ADDRESS_ID, address)
    corners = BOARD.object_points().astype(float)
    ground_endpoints = cv.projectPoints(
        corners[[-BOARD.columns, -1]], np.asarray(ground_rotation),
        np.asarray(ground_translation), MATRIX, DISTORTION,
    )[0].reshape(-1, 2).tolist()
    _, _, evidence = _curved_draft(family, hide_fifth=True) if family == "wood" else _draft()
    original_matrix = np.asarray(json.loads(evidence["optics_candidate_json"])["optics"]["camera_matrix"])
    shot_images, points = [], []
    for row in evidence["annotations"]:
        markers = _reproject(list(row["marker_xy_px_by_id"].values()), original_matrix)
        rim = _reproject(row["rim_xy_px"], original_matrix)
        image = np.full(SIZE[::-1], 40, np.uint8)
        cv.fillConvexPoly(image, np.rint(rim).astype(np.int32), 130)
        for point in markers:
            cv.circle(image, tuple(np.rint(point).astype(int)), 2, 248, -1)
        shot_images.append(image)
        points.append({"markers": markers, "rim": rim})
    _write_recording(root, SHOT_ID, shot_images, delivery=True)
    return {
        "board_id": BOARD_ID, "shot_id": SHOT_ID, "mode": MODE,
        "ground_board_id": GROUND_BOARD_ID, "ground_board_endpoints_px": ground_endpoints,
        "ground_address_id": GROUND_ADDRESS_ID, "ground_address_center_px": address_center,
        "ground_address_radius_px": address_radius,
        "board": [BOARD.columns, BOARD.rows, BOARD.square_size_mm],
        "frames": points, "face": evidence["face_reference"],
        "ball_radius_mm": evidence["ball_radius_mm"],
        "phase_hypotheses": evidence["phase_hypotheses"],
        "contact_xy_mm": [12, -9] if family == "wood" else [9, 6],
    }
