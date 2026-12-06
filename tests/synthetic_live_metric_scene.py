"""Known curved contact scene for the standalone hardware-free USB fixture."""

import json

import cv2 as cv
import numpy as np

# pylint: disable=no-member

IDENTITY = "synthetic camera"
MATRIX = np.array([[650., 0, 320.], [0, 645., 240.], [0, 0, 1.]])
DISTORTION = np.array([-.12, .02, .002, -.003, 0.])
ROTATION = cv.Rodrigues(np.array([.22, -.28, .17]))[0] @ np.diag([1., -1., -1.])
TRANSLATION = np.array([27., -11., 430.])
BULGE, ROLL, BALL_RADIUS = 270., 240., 21.3
MARKERS_XY = np.array([[-41., -21.], [40., -20.], [39., 21.], [-36., 20.], [5., 15.]])


def _depth(x, y):
    return np.sqrt(BULGE**2 - x**2) - BULGE + np.sqrt(ROLL**2 - y**2) - ROLL


def _project(xyz, rotation, translation):
    return cv.projectPoints(xyz, rotation, translation, MATRIX, DISTORTION)[0].reshape(-1, 2)


def _ball_rim(center):
    axis = center / np.linalg.norm(center)
    right = np.cross([0, 1, 0], axis)
    right /= np.linalg.norm(right)
    down = np.cross(axis, right)
    angles = np.linspace(0, 2 * np.pi, 96, endpoint=False)
    half = np.arcsin(BALL_RADIUS / np.linalg.norm(center))
    rays = np.cos(half) * axis + np.sin(half) * (
        np.cos(angles)[:, None] * right + np.sin(angles)[:, None] * down
    )
    return _project(rays, np.zeros(3), np.zeros(3))


def _contact_frames(markers):
    normal = np.array([0., 5 / np.sqrt(ROLL**2 - 25), 1.])
    normal /= np.linalg.norm(normal)
    globe = ROTATION @ (np.array([0., 5., _depth(0, 5)]) + BALL_RADIUS * normal) + TRANSLATION
    rotation = cv.Rodrigues(ROTATION)[0]
    for phase in (-1, 1):
        center = globe + ROTATION @ np.array([phase * 12., 0., 0.])
        tvec = TRANSLATION + ROTATION @ np.array([phase * 14., 0., phase * 8.])
        frame = np.full((480, 640), 26, np.uint8)
        cv.fillConvexPoly(frame, np.rint(_ball_rim(center)).astype(np.int32), 195)
        for marker in _project(markers, rotation, tvec):
            cv.circle(frame, tuple(np.rint(marker).astype(int)), 2, 245, -1)
        yield frame


def synthetic_curved_contact(mode):
    """Return original synthetic pixels and a matching test profile, without pytest."""
    x, y = MARKERS_XY.T
    markers = np.column_stack((MARKERS_XY, _depth(x, y)))
    # Exact reference projection from the existing independently specified test camera pose.
    reference_rotation = ROTATION @ cv.Rodrigues(np.array([0., np.deg2rad(-2), 0.]))[0]
    reference_translation = TRANSLATION + ROTATION @ np.array([-8., 0., -2.])
    reference_rvec = cv.Rodrigues(reference_rotation)[0]
    reference_projected = _project(markers, reference_rvec, reference_translation)
    reference_px = reference_projected[::-1].tolist()
    optics = {
        "schema": "openflight-real-shot-calibration-candidate-v1", "camera_identity": IDENTITY,
        "mode": mode, "recording_id": "separate-curved-optics",
        "board": {"columns": 7, "rows": 5, "square_size_mm": 20},
        "optics": {"camera_matrix": MATRIX.tolist(), "distortion": DISTORTION.tolist(),
                   "fit_rms_px": .12, "held_out_rms_px": [.2, .15, .16]},
    }
    club = {
        "club": "fixture", "camera_identity": IDENTITY, "mode": mode,
        "calibration_json": json.dumps(optics), "reference_px": reference_px,
    }
    ids = [f"dot-{index}" for index in range(len(markers))]
    setup = {
        "schema": "openflight-live-metric-setup-v1",
        "face_reference": {
            "surface": "curved", "family": "wood", "model_id": "synthetic-curved",
            "evidence_source": "independent two-radius virtual surface",
            "marker_xyz_mm": markers.tolist(),
            "face_outline_xy_mm": [[-42, -24], [42, -24], [42, 24], [-42, 24]],
            "bulge_radius_mm": BULGE, "roll_radius_mm": ROLL,
        },
        "marker_ids_in_face_order": ids, "reference_marker_ids": ids[::-1],
        "reference_confirmed": True,
        "marker_binding_source": "independent synthetic landmark identity",
        "ball_radius_mm": BALL_RADIUS, "ball_radius_source": "known synthetic sphere",
    }
    return club, setup, tuple(_contact_frames(markers))
