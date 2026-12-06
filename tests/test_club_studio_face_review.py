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


def _outline(curved=False):
    radii = np.array([240., 190.])
    return {
        "source_sha256": "a" * 64,
        "perimeter": [
            [x, y, _sag(np.array([x, y]), radii)[0] if curved else 0]
            for x, y in [(-42, -28), (42, -28), (42, 28), (-42, 28)]
        ],
    }


@pytest.mark.parametrize("curved", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
def test_outline_returns_only_digest_linked_model_bounds(client, curved, reverse):
    """Store no profile, and report projected chord dimensions for either winding."""
    payload = _payload(curved)
    payload["outline"] = _outline(curved)
    if reverse:
        payload["outline"]["perimeter"].reverse()
    response = client.post(URL, json=payload, headers=HEADERS)
    assert response.status_code == 200, response.json
    assert response.headers["Cache-Control"] == "no-store"
    result = response.json["outline_review"]
    assert result["physically_validated"] is False
    assert result["source_sha256"] == "a" * 64
    assert result["proposed_centre_source_xyz"] == [0, 0, 0]
    assert result["vertex_count"] == 4
    assert result["heel_to_toe_chord_mm"] == pytest.approx(84)
    assert result["bottom_to_top_chord_mm"] == pytest.approx(56)
    assert result["max_perimeter_residual_mm"] < .001


@pytest.mark.parametrize(("change", "message"), [
    ("crossing", "non-crossing"),
    ("centre_outside", "centre"),
    ("centre_edge", "centre"),
    ("samples_outside", "enclose all"),
    ("duplicate", "non-crossing"),
    ("off_surface", "disagree"),
    ("reuse_held", "cannot also be"),
    ("over_limit", "24"),
    ("invalid_digest", "SHA-256"),
])
def test_outline_refuses_ambiguous_or_unbound_evidence(client, change, message):
    """An invalid perimeter cannot produce an outline result."""
    payload = _payload()
    outline = payload["outline"] = _outline()
    points = outline["perimeter"]
    if change == "crossing":
        points[1], points[2] = points[2], points[1]
    elif change in ("centre_outside", "centre_edge"):
        points[0][0] = points[3][0] = 1 if change == "centre_outside" else 0
    elif change == "samples_outside":
        points[0][0] = points[3][0] = -25
    elif change == "duplicate":
        points[1] = points[0]
    elif change == "off_surface":
        points[0][2] = 0.2
    elif change == "reuse_held":
        points[0] = payload["held_out"][0]
    elif change == "over_limit":
        outline["perimeter"] = points * 7
    else:
        outline["source_sha256"] = "not a digest"
    response = client.post(URL, json=payload, headers=HEADERS)
    assert response.status_code == 422
    assert message in response.json["error"]
    assert "outline_review" not in response.json


def test_curve_outline_refuses_extrapolation_beyond_radius_domain(client):
    """Model checks do not extrapolate a perimeter beyond the reviewed sag domain."""
    payload = _payload(True)
    outline = payload["outline"] = _outline(True)
    outline["perimeter"][1][0] = outline["perimeter"][2][0] = 260
    response = client.post(URL, json=payload, headers=HEADERS)
    assert response.status_code == 422
    assert "curved surface domain" in response.json["error"]


@pytest.mark.parametrize("curved", [False, True])
def test_review_right_handed_club_keeps_outward_normal_and_anatomical_toe(client, curved):
    """The anatomical toe axis can have the opposite sign from proper model-frame X."""
    payload = _payload(curved)
    payload["axes"]["toe"] = [-25, 0, 0]
    payload["face_handedness"] = "right"
    payload["outline"] = _outline(curved)
    response = client.post(URL, json=payload, headers=HEADERS)
    assert response.status_code == 200
    result = response.json
    assert result["physically_validated"] is False
    assert result["axes_in_source_coordinates"] == np.eye(3).tolist()
    assert result["anatomical_toe_in_source_coordinates"] == [-1, 0, 0]
    assert result["outline_review"]["heel_to_toe_chord_mm"] == pytest.approx(84.)
    if curved:
        assert result["bulge_radius_mm"] == pytest.approx(240., abs=.01)
        assert result["roll_radius_mm"] == pytest.approx(190., abs=.01)
    payload["face_handedness"] = "left"
    assert client.post(URL, json=payload, headers=HEADERS).status_code == 422
