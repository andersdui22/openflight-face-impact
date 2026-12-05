"""Optional sole review recomputes from the exact selected scan bytes."""

import json
from hashlib import sha256
from io import BytesIO

import pytest
from test_club_studio_registration_review import _payload

from openflight import server

_URL = "/api/face-impact/camera-setup/club-studio-sole-review?format=obj"
_HEADER = {"X-OpenFlight-Camera-Setup": "1"}
_MESH = b"v 0 0 0\nv 8 0 0\nv 0 5 0\nv 8 5 0\nf 1 2 3\nf 2 4 3\n"


@pytest.fixture
def case(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "mock_mode", True)
    archive = tmp_path / "session.sqlite3"
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", archive)
    registration = _payload()
    registration["mesh_sha256"] = registration["scale"]["mesh_sha256"] = sha256(_MESH).hexdigest()
    evidence = {
        "registration": registration, "triangle_indexes": [0, 1],
        "measurement_frame_id": registration["evidence"]["measurement_frame_id"], "sole_patch_confirmed": True,
    }
    return server.app.test_client(), archive, evidence


def _post(client, evidence, *, payload=_MESH, headers=_HEADER):
    return client.post(_URL, data={"mesh": (BytesIO(payload), "club.obj"), "evidence": json.dumps(evidence)},
                       headers=headers)


def test_checks_original_mesh_and_separate_measured_registration_without_saving(case):
    client, archive, evidence = case
    response = _post(client, evidence)
    assert response.status_code == 200, response.json
    result = response.json
    assert response.headers["Cache-Control"] == "no-store"
    assert result["mesh_sha256"] == sha256(_MESH).hexdigest()
    assert result["triangle_indexes"] == [0, 1] and result["vertex_count"] == 4
    assert result["registration_max_check_mm"] < 1e-8
    assert result["archived"] is result["physically_validated"] is False
    assert not archive.exists()


@pytest.mark.parametrize("change", ["other bytes", "different frame", "no consent", "wrong triangle", "not measured"])
def test_declines_non_matching_or_unreviewed_sole(case, change):
    client, archive, evidence = case
    payload = _MESH
    if change == "other bytes":
        payload += b"# rendered replacement\n"
    if change == "different frame":
        evidence["measurement_frame_id"] = "elsewhere"
    if change == "no consent":
        evidence["sole_patch_confirmed"] = False
    if change == "wrong triangle":
        evidence["triangle_indexes"] = [5]
    if change == "not measured":
        evidence["registration"]["confirmed_pairs"] = False
    response = _post(client, evidence, payload=payload)
    assert response.status_code == 422 and set(response.json) == {"error"}
    assert not archive.exists()


def test_uses_existing_local_route_guard(case):
    client, _, evidence = case
    assert _post(client, evidence, headers={}).status_code == 403
