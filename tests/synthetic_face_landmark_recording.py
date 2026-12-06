"""A frozen-USB-fixture-only board and face landmark source with known 3D geometry."""

import json
from hashlib import sha256

import cv2 as cv
import numpy as np


def make_face_landmark_recording(archive_path):
    """Provide finalized synthetic rasters and independently reviewed pixel picks."""
    identity = "synthetic-face-landmark-review"
    recording_id = "5" * 32
    path = archive_path.with_suffix(".recordings") / recording_id
    path.mkdir(parents=True)
    mode = {"width": 640, "height": 480, "pixel_format": "GRAY8"}
    poses = (
        ((.15, .10, .10), (-90, -70, 430)),
        ((-.20, .22, .00), (-42, -58, 510)),
        ((.32, -.18, .05), (-64, -52, 396)),
        ((-.04, -.25, .00), (-51, -54, 566)),
        ((.10, .35, .00), (-58, -42, 454)),
    )
    matrix = np.array([[650., 0, 320.], [0, 640., 240.], [0, 0, 1.]])
    distortion = np.zeros(5)
    board = np.array([(column * 14., row * 14., 0.) for row in range(5) for column in range(6)])
    known = {"toe": [72., 32., 9.], "top": [44., 51., 12.]}
    rows, metadata = [], []
    with (path / "frames.bin").open("wb") as stream:
        for index, (rotation, translation) in enumerate(poses):
            lens = (np.array(rotation), np.array(translation, dtype=float), matrix, distortion)
            corners = cv.projectPoints(board, *lens)[0].reshape(-1, 2)
            points = cv.projectPoints(np.array(list(known.values())), *lens)[0].reshape(-1, 2)
            frame = np.full((480, 640), 18 + index, dtype=np.uint8)
            for x, y in np.rint(points).astype(int):
                cv.circle(frame, (int(x), int(y)), 3, 240, -1)
            raw = frame.tobytes()
            digest = sha256(raw).hexdigest()
            metadata.append({"index": index, "offset": stream.tell(), "size": len(raw), "sha256": digest})
            stream.write(raw)
            rows.append({"index": index, "frame_sha256": digest, "board_pixels_px": corners.tolist(),
                         "marker_pixels_px": dict(zip(known, points.tolist(), strict=True))})
    (path / "recording.json").write_text(json.dumps({
        "id": recording_id, "schema": "openflight-continuous-v1", "source": "synthetic_camera_setup_fixture",
        "mode": mode, "identity": {"opened": identity},
    }), encoding="utf-8")
    (path / "frames.jsonl").write_text("".join(json.dumps(row) + "\n" for row in metadata), encoding="utf-8")
    (path / "result.json").write_text(json.dumps({"state": "complete", "written": len(rows)}), encoding="utf-8")
    optics = {
        "schema": "openflight-real-shot-calibration-candidate-v1", "recording_id": "separate-known-synthetic-optics",
        "camera_identity": identity, "mode": mode, "board": {"columns": 6, "rows": 5, "square_size_mm": 14.},
        "optics": {"camera_matrix": matrix.tolist(), "distortion": distortion.tolist(),
                   "fit_rms_px": .01, "held_out_rms_px": [.01, .01, .01]},
    }
    return {
        "request": {"id": recording_id, "optics_candidate_json": json.dumps(optics),
                    "rigid_board_attachment_confirmed": True, "visible_face_landmarks_confirmed": True,
                    "landmark_ids": list(known), "annotations": {"fit_views": rows[:3], "validation_views": rows[3:]}},
        "known_xyz_board_mm": known,
    }
