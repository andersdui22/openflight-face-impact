"""The protected Club Studio API reads bytes only, with no registration."""

from hashlib import sha256

import pytest

from openflight import server
from openflight.camera.club_mesh_import import MAX_MESH_BYTES

ROUTE = "/api/face-impact/camera-setup/club-mesh-preview?format=obj"
SETUP = {"X-OpenFlight-Camera-Setup": "1", "Content-Type": "application/octet-stream"}
TRIANGLE = b"v 0 0 0\nv 2 0 0\nv 0 3 0\nf 1 2 3\n"


@pytest.fixture(name="preview_client")
def _preview_client(monkeypatch):
    """Use the ordinary protected app blueprint, without a camera."""
    monkeypatch.setattr(server, "mock_mode", True)
    return server.app.test_client()


def test_local_preview_preserves_geometry_and_provenance(preview_client):
    """Return source-space geometry, never physical data."""
    response = preview_client.post(ROUTE, data=TRIANGLE, headers=SETUP)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json == {
        "units": "unknown",
        "sourceFormat": "obj",
        "sourceSha256": sha256(TRIANGLE).hexdigest(),
        "vertices": [[0, 0, 0], [2, 0, 0], [0, 3, 0]],
        "triangles": [[0, 1, 2]],
        "physicallyValidated": False,
    }


def test_enforces_camera_setup_guard(preview_client, monkeypatch):
    """Existing loopback, header, origin and mode constraints apply to mesh bytes."""
    assert preview_client.post(ROUTE, data=TRIANGLE).status_code == 403
    assert preview_client.post(
        ROUTE, data=TRIANGLE, headers={**SETUP, "Origin": "https://example.invalid"},
    ).status_code == 403
    assert preview_client.post(
        ROUTE, data=TRIANGLE, headers=SETUP, environ_overrides={"REMOTE_ADDR": "192.0.2.1"},
    ).status_code == 403
    monkeypatch.setattr(server, "mock_mode", False)
    assert preview_client.post(ROUTE, data=TRIANGLE, headers=SETUP).status_code == 409


def test_upload_limit_does_not_enlarge_other_setup_actions(preview_client):
    """Only this bytes endpoint may exceed the existing camera setup JSON limit."""
    padded = TRIANGLE + (b"#comment\r\n" * 15000)
    assert preview_client.post(ROUTE, data=padded, headers=SETUP).status_code == 200
    oversized = preview_client.post(ROUTE, data=b"0" * (MAX_MESH_BYTES + 1), headers=SETUP)
    assert oversized.status_code == 413
    other = ROUTE.replace("club-mesh-preview", "inventory")
    assert preview_client.post(other, data=padded, headers=SETUP).status_code == 413


def test_preview_only_accepts_supported_explicit_bytes(preview_client):
    """Neither JSON paths nor unknown formats may open local files."""
    assert preview_client.post(ROUTE, json={"path": "some.obj"}, headers={
        "X-OpenFlight-Camera-Setup": "1",
    }).status_code == 415
    assert preview_client.post(ROUTE, data=b"", headers=SETUP).status_code == 400
    assert preview_client.post(ROUTE, data=b"file.obj", headers=SETUP).status_code == 422
    assert preview_client.post(
        ROUTE.replace("format=obj", "format=txt"), data=TRIANGLE, headers=SETUP,
    ).status_code == 422
