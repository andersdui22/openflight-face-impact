"""Detached Club Studio candidate only; fixtures establish no physical result."""

from itertools import product

import numpy as np
import pytest

from openflight import server
from openflight.camera.real_shot_metric import _sag

URL = "/api/face-impact/camera-setup/club-studio-face-review"
HEADERS = {"X-OpenFlight-Camera-Setup": "1"}


def _surface(xs, ys, curved):
    radii = np.array([240., 190.])
    return [
        [x, y, _sag(np.array([x, y]), radii)[0] if curved else 0]
        for x, y in product(xs, ys)
    ]


@pytest.fixture(name="client")
def _client(monkeypatch):
    """Exercise the protected local setup branch without camera access."""
    monkeypatch.setattr(server, "mock_mode", True)
    return server.app.test_client()


def _payload(curved=False):
    return {
        "axes": {"centre": [0, 0, 0], "toe": [25, 0, 0], "top": [0, 16, 0],
                 "view_outward": [0, 0, 1]},
        "fit": _surface([-36, -19, 5, 34], [-22, -13, 14, 21], curved),
        "held_out": _surface([-24, 14, 26], [-15, 19], curved),
        "scale": {
            "reference": {"endpoints": [[-16, 1, 0], [16, 1, 0]], "measured_mm": 32},
            "check": {"endpoints": [[-12, -15, 0], [-12, 15, 0]], "measured_mm": 30},
            "max_error_mm": .15,
            "confirmed_readings": True,
        },
        "surface": "curved" if curved else "planar", "confirmed_review": True,
    }


@pytest.mark.parametrize("curved", [False, True])
def test_review_returns_only_model_consistency(client, curved):
    """A synthetic plane or two resolved radii use separate held-out points."""
    response = client.post(URL, json=_payload(curved), headers=HEADERS)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    result = response.json
    assert result["physically_validated"] is False
    assert result["axes_in_source_coordinates"] == np.eye(3).tolist()
    assert result["fit_count"] == 16 and result["held_out_count"] == 6
    assert result["held_out_max_error_mm"] < .001
    if curved:
        assert result["bulge_radius_mm"] == pytest.approx(240., abs=.01)
        assert result["roll_radius_mm"] == pytest.approx(190., abs=.01)
    else:
        assert result["bulge_radius_mm"] is None and result["roll_radius_mm"] is None


@pytest.mark.parametrize(("change", "message"), [
    ("opposite", "outward direction"),
    ("unconfirmed", "Confirm the face side"),
    ("same_fit", "must be distinct"),
    ("axis_overlap", "cannot also define"),
    ("scale_overlap", "cannot also define"),
    ("short_check", "eight fit points"),
    ("no_width", "coverage in both"),
    ("discordant", "separately held-out"),
    ("different_scale", "disagrees with model scale"),
])
def test_invalid_or_ambiguous_review_withholds_candidate(client, change, message):
    """Insufficient or contradictory model evidence fails without an estimate."""
    payload = _payload()
    if change == "opposite":
        payload["axes"]["view_outward"] = [0, 0, -1]
    elif change == "unconfirmed":
        payload["confirmed_review"] = False
    elif change == "same_fit":
        payload["held_out"][0] = payload["fit"][0]
    elif change == "axis_overlap":
        payload["held_out"][0] = payload["axes"]["centre"]
    elif change == "scale_overlap":
        payload["held_out"][0] = payload["scale"]["check"]["endpoints"][0]
    elif change == "short_check":
        payload["held_out"] = payload["held_out"][:3]
    elif change == "no_width":
        payload["fit"] = [[x, 0, 0] for x in range(-20, 20, 4)]
    elif change == "discordant":
        payload["held_out"][0][2] = .5
    else:
        payload["scale"]["check"]["measured_mm"] = 38
    response = client.post(URL, json=payload, headers=HEADERS)
    assert response.status_code == 422
    assert message in response.json["error"]
    assert "axes_in_source_coordinates" not in response.json


def test_existing_local_guard_is_applied(client):
    """The new dispatch path inherits the usual local setup protection."""
    assert client.post(URL, json=_payload()).status_code == 403
