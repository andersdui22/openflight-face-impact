"""Local optional scan review stays detached from camera and saved calibration."""

from dataclasses import asdict

import pytest
from test_club_mesh_landmark_registration import CHECK, FIT, SCALE, SOURCE_HASH

from openflight import server

URL = "/api/face-impact/camera-setup/club-studio-registration-review"
HEADERS = {"X-OpenFlight-Camera-Setup": "1"}


@pytest.fixture(name="client")
def _client(monkeypatch):
    monkeypatch.setattr(server, "mock_mode", True)
    return server.app.test_client()


def _payload():
    return {
        "mesh_sha256": SOURCE_HASH,
        "scale": {
            "mesh_sha256": SOURCE_HASH,
            "evidence_id": SCALE.evidence_id,
            "review": {
                "reference": asdict(SCALE.reference),
                "check": asdict(SCALE.check),
                "max_error_mm": SCALE.max_error_mm,
                "confirmed_readings": True,
            },
        },
        "fit": [asdict(pair) for pair in FIT],
        "held_out": [asdict(pair) for pair in CHECK],
        "evidence": {
            "measurement_frame_id": "synthetic-face",
            "fit_evidence_id": "fit-fixture",
            "held_out_evidence_id": "independent-check-fixture",
            "max_error_mm": 0.1,
        },
        "confirmed_pairs": True,
    }


def test_returns_only_detached_registration(client):
    response = client.post(URL, json=_payload(), headers=HEADERS)
    assert response.status_code == 200, response.json
    result = response.json
    assert response.headers["Cache-Control"] == "no-store"
    assert result["mesh_sha256"] == SOURCE_HASH
    assert result["fit_max_error_mm"] < 1e-10
    assert result["held_out_max_error_mm"] < 1e-10
    assert result["mesh_to_face_after_scaling"]["translation_mm"] == pytest.approx([4, -13, 22])
    assert not result["physically_validated"] and not result["metric_impact_ready"]


@pytest.mark.parametrize(
    "change", ["guard", "stale", "confirmation", "scale", "held_out", "evidence", "extra"]
)
def test_failed_review_does_not_return_transform_or_mm(client, change):
    data = _payload()
    if change == "guard":
        response = client.post(URL, json=data)
        assert response.status_code == 403
    else:
        if change == "stale":
            data["scale"]["mesh_sha256"] = "a" * 64
        elif change == "confirmation":
            data["confirmed_pairs"] = False
        elif change == "scale":
            data["scale"]["review"]["confirmed_readings"] = False
        elif change == "held_out":
            data["held_out"][0]["face_xyz_mm"] = [5, 6, 8]
        elif change == "evidence":
            data["evidence"]["fit_evidence_id"] = data["scale"]["evidence_id"]
        else:
            data["apply_to_profile"] = True
        response = client.post(URL, json=data, headers=HEADERS)
        assert response.status_code == 422
    assert set(response.json) == {"error"}


def test_explicit_right_club_accepts_anatomical_axis_parity_but_preserves_a_proper_transform(client):
    data = _payload()
    data["evidence"]["face_handedness"] = "right"
    for pair in (*data["fit"], *data["held_out"]):
        x, y, z = pair["face_xyz_mm"]
        pair["face_xyz_mm"] = [-x, y, z]
    response = client.post(URL, json=data, headers=HEADERS)
    assert response.status_code == 200, response.json
    result = response.json
    assert result["face_handedness"] == "right"
    assert result["mesh_to_face_after_scaling"]["translation_mm"] == pytest.approx([4, -13, 22])
    assert not result["metric_impact_ready"] and not result["physically_validated"]
    data["evidence"]["face_handedness"] = "left"
    assert client.post(URL, json=data, headers=HEADERS).status_code == 422
