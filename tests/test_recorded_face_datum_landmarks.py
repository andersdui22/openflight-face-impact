"""Face landmark intervals use original receipts and held-out camera views."""

from copy import deepcopy

import numpy as np
import pytest
import test_real_shot_multiview_calibration as reference
from test_real_shot_recorded_correspondence import _recording

from openflight.camera.recorded_face_datum_landmarks import review_recording_face_datum_landmarks


def test_separately_identified_landmarks_are_triangulated_without_admitting_impact(monkeypatch, tmp_path):
    data, path, manifest, original = _recording(monkeypatch, tmp_path)
    manifest["state"] = "complete"
    data["visible_face_landmarks_confirmed"] = True
    mapping = {"dot-1": "reference-origin", "dot-4": "face-landmark"}
    data["landmark_ids"] = list(mapping.values())
    for split in data["annotations"].values():
        for view in split:
            view["marker_pixels_px"] = {label: view["marker_pixels_px"][before] for before, label in mapping.items()}
    with path.open("rb") as stream:
        result = review_recording_face_datum_landmarks(stream, manifest, data)
    expected, *_ = reference._case()
    assert [row["label"] for row in result["landmarks"]] == data["landmark_ids"]
    assert np.allclose([row["xyz_board_mm"] for row in result["landmarks"]], expected[[1, 4], :])
    assert not result["face_origin_known"] and not result["physically_validated"]
    assert not result["metric_impact_ready"]
    assert path.read_bytes() == original

    wrong = deepcopy(data)
    wrong["annotations"]["validation_views"][0]["marker_pixels_px"]["reference-origin"][0] += 5
    with path.open("rb") as stream, pytest.raises(ValueError, match="held-out marker projection"):
        review_recording_face_datum_landmarks(stream, manifest, wrong)

    invalid = deepcopy(data)
    invalid["annotations"]["validation_views"][0] = deepcopy(invalid["annotations"]["fit_views"][0])
    with path.open("rb") as stream, pytest.raises(ValueError, match="different recorded frame payload"):
        review_recording_face_datum_landmarks(stream, manifest, invalid)

    with path.open("rb") as stream, pytest.raises(ValueError, match="same observed face landmark"):
        review_recording_face_datum_landmarks(stream, manifest, {**data, "visible_face_landmarks_confirmed": False})


def test_desktop_route_requires_local_authority_and_does_not_save_measurements(monkeypatch, tmp_path):
    from test_real_shot_recorded_correspondence import DESKTOP, LOCAL

    from openflight import server

    data, path, manifest, original = _recording(monkeypatch, tmp_path)
    manifest["state"] = "complete"
    data["visible_face_landmarks_confirmed"] = True
    data["landmark_ids"] = ["toe"]
    endpoint = "/api/face-impact/camera-setup/multiview-face-landmarks"
    for split in data["annotations"].values():
        for view in split:
            view["marker_pixels_px"] = {"toe": view["marker_pixels_px"]["dot-2"]}
    client = server.app.test_client()
    assert client.post(endpoint, json=data).status_code == 403
    assert client.post(endpoint, json=data, headers=LOCAL).status_code == 403
    result = client.post(endpoint, json=data, headers=DESKTOP)
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    expected, *_ = reference._case()
    assert result.json["landmarks"][0]["xyz_board_mm"] == pytest.approx(expected[2])
    assert not result.json["face_origin_known"] and not result.json["metric_impact_ready"]
    assert path.read_bytes() == original
    assert sorted(p.name for p in tmp_path.iterdir()) == ["frames.bin"]
