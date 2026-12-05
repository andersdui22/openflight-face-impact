"""Transient measured-span consistency checks on synthetic source points."""

import pytest

from openflight import server

URL = "/api/face-impact/camera-setup/club-mesh-scale-review"
SETUP = {"X-OpenFlight-Camera-Setup": "1"}


@pytest.fixture(name="scale_payload")
def _scale_payload():
    """Return simulated readings for a model with synthetic factor 2."""
    return {
        "reference": {"endpoints": [[0, 0, 0], [4, 0, 0]], "measured_mm": 8},
        "check": {"endpoints": [[0, 1, 0], [0, 4, 0]], "measured_mm": 6.125},
        "max_error_mm": 0.125,
        "confirmed_readings": True,
    }


@pytest.fixture(name="local_client")
def _local_client(monkeypatch):
    """Exercise the ordinary local endpoint and never open a camera."""
    monkeypatch.setattr(server, "mock_mode", True)
    return server.app.test_client()


def test_returns_candidate_at_exact_error_limit(local_client, scale_payload):
    """The allowed boundary matches the existing face candidate scale check."""
    response = local_client.post(URL, json=scale_payload, headers=SETUP)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json == {
        "mm_per_source_unit": 2.0,
        "check_discrepancy_mm": 0.125,
        "max_error_mm": 0.125,
        "physically_validated": False,
    }


@pytest.mark.parametrize("reading", [6.12501, -6, 0, "6", True, float("nan")])
def test_rejects_disagreement_and_invalid_readings(local_client, scale_payload, reading):
    """No ratio is returned for invalid or disproportionate check evidence."""
    scale_payload["check"]["measured_mm"] = reading
    response = local_client.post(URL, json=scale_payload, headers=SETUP)
    assert response.status_code == 422
    assert "mm_per_source_unit" not in response.json


@pytest.mark.parametrize("points", [
    [[0, 0, 0], [4, 0, 0]],
    [[4, 0, 0], [0, 0, 0]],
    [[0, 1, 0], [4, 0, 0]],
    [[4, 4, 0], [4, 4, 0]],
    [[False, 1, 0], [0, 4, 0]],
    [[0, 1, 0], [0, 4]],
    [[float("inf"), 1, 0], [0, 4, 0]],
])
def test_rejects_missing_distinct_numerical_geometry(local_client, scale_payload, points):
    """Each span uses checked, distinct XYZ coordinates."""
    scale_payload["check"]["endpoints"] = points
    assert local_client.post(URL, json=scale_payload, headers=SETUP).status_code == 422


def test_requires_confirmation_limit_and_protected_local_request(local_client, scale_payload):
    """The candidate action cannot infer missing measurement authority or tolerance."""
    assert local_client.post(URL, json=scale_payload).status_code == 403
    assert local_client.post(
        URL, json=scale_payload, headers={**SETUP, "Origin": "https://example.invalid"},
    ).status_code == 403
    for key, value in [("confirmed_readings", False), ("max_error_mm", None)]:
        response = local_client.post(URL, json={**scale_payload, key: value}, headers=SETUP)
        assert response.status_code == 422


def test_refuses_nonrepresentable_factor(local_client, scale_payload):
    """Extremely small spans cannot leak an infinite ratio."""
    scale_payload["reference"]["endpoints"][1][0] = 1e-320
    assert local_client.post(URL, json=scale_payload, headers=SETUP).status_code == 422
