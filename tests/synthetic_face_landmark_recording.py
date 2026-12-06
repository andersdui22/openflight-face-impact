"""A frozen-USB-fixture-only board and face landmark source with known 3D geometry."""

import json
from hashlib import sha256

import cv2 as cv
import numpy as np


def _make_recording(archive_path, recording_id, known, *, patch_case=False):
    """Provide finalized synthetic rasters and independently reviewed pixel picks."""
    identity = "synthetic-face-landmark-review"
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
    if patch_case:
        mode.update(pixel_format="NV12", format=2, numerator=210, denominator=1)
        poses = (poses[0], ((.155, .10, .10), (-87, -72, 430)), *poses[2:])
    texture = np.random.default_rng(726).integers(30, 230, size=(21, 21), dtype=np.uint8)
    match_pixels = []
    matrix = np.array([[650., 0, 320.], [0, 640., 240.], [0, 0, 1.]])
    distortion = np.zeros(5)
    board = np.array([(column * 14., row * 14., 0.) for row in range(5) for column in range(6)])
    rows, metadata = [], []
    with (path / "frames.bin").open("wb") as stream:
        for index, (rotation, translation) in enumerate(poses):
            lens = (np.array(rotation), np.array(translation, dtype=float), matrix, distortion)
            corners = cv.projectPoints(board, *lens)[0].reshape(-1, 2)
            points = cv.projectPoints(np.array(list(known.values())), *lens)[0].reshape(-1, 2)
            frame = np.full((480, 640), 18 + index, dtype=np.uint8)
            for x, y in np.rint(points).astype(int):
                cv.circle(frame, (int(x), int(y)), 3, 240, -1)
            if patch_case and index < 2:
                x, y = np.rint(points[list(known).index("surface-1")]).astype(int)
                frame[y - 10:y + 11, x - 10:x + 11] = texture + 15 * index
                match_pixels.append([int(x), int(y)])
            raw = frame.tobytes()
            if patch_case:
                raw += bytes([128]) * (frame.size // 2)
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
        **({"known_match_pixels": match_pixels} if patch_case else {}),
    }


def make_face_landmark_recording(archive_path):
    """Provide recorded landmark-only evidence without an assumed face datum."""
    return _make_recording(archive_path, "5" * 32, {"toe": [72., 32., 9.], "top": [44., 51., 12.]})


def make_club_surface_recording(archive_path, *, patch_case=False):
    """Provide distinct recorded curved-face landmarks and an independent physical scale."""
    from openflight.camera.recorded_club_surface_review import CHECK_IDS, EDGE_IDS, FIT_IDS

    def point(x, y):
        sag = np.sqrt(250**2 - x*x) - 250 + np.sqrt(180**2 - y*y) - 180
        return [53. + x, 49. - y, -13. - sag]

    known = {"centre": point(0, 0), "toe": point(-28, 0), "top": point(0, 12)}
    for names, coords in (
        (FIT_IDS, [(x, y) for x in (-34, -12, 12, 34) for y in (-20, 20)]),
        (CHECK_IDS, [(-19, -11), (19, 9), (-22, 16), (22, -16)]),
        (EDGE_IDS, [(-40, -25), (40, -25), (40, 25), (-40, 25)]),
    ):
        known.update(zip(names, (point(x, y) for x, y in coords), strict=True))
    known.update({"span-start": [10., 8., 0.], "span-end": [45., 8., 0.]})
    output = _make_recording(archive_path, ("7" if patch_case else "6") * 32, known, patch_case=patch_case)
    output["request"].update({
        "surface": "curved", "face_handedness": "right", "strike_side_confirmed": True,
        "scale_check": {"measured_mm": 35, "confirmed_independent": True},
    })
    return output

def fit_patch_fixture_hashes(archive_path):
    """Fingerprint the fixed synthetic recording only, for the smoke test."""
    directory = archive_path.with_suffix(".recordings") / ("7" * 32)
    return {
        name: sha256((directory / name).read_bytes()).hexdigest()
        for name in ("recording.json", "frames.jsonl", "result.json", "frames.bin")
    }
