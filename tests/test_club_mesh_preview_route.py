"""The protected Club Studio API reads bytes only, with no registration."""

from hashlib import sha256
from struct import pack

import pytest

from openflight import server
from openflight.camera.club_mesh_candidate import import_club_mesh_candidate
from openflight.camera.club_mesh_import import MAX_MESH_BYTES

ROUTE = "/api/face-impact/camera-setup/club-mesh-preview?format=obj"
SETUP = {"X-OpenFlight-Camera-Setup": "1", "Content-Type": "application/octet-stream"}
TRIANGLE = b"v 0 0 0\nv 2 0 0\nv 0 3 0\nf 1 2 3\n"
PLY_FORMAT = (
    "ply\nformat {format} 1.0\nelement vertex 3\n"
    "property uchar blue\nproperty float x\nproperty uchar red\n"
    "property float y\nproperty uchar green\nproperty float z\n"
    "element face 1\nproperty list uchar int vertex_indices\nend_header\n"
)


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


@pytest.mark.parametrize("fmt,endian", (("ascii", ""), ("binary_little_endian", "<"), ("binary_big_endian", ">")))
def test_ply_preview_reads_source_8bit_rgb_without_changing_geometry(preview_client, fmt, endian):
    rows = [(30, 0, 10, 0, 20, 0), (60, 2, 40, 0, 50, 0), (90, 0, 70, 3, 80, 0)]
    header = PLY_FORMAT.format(format=fmt).encode()
    if endian:
        body = b"".join(pack(endian + "BfBfBf", *row) for row in rows) + pack(endian + "Biii", 3, 0, 1, 2)
    else:
        body = ("\n".join(" ".join(map(str, row)) for row in rows) + "\n3 0 1 2\n").encode()
    raw = header + body
    response = preview_client.post(ROUTE.replace("format=obj", "format=ply"), data=raw, headers=SETUP)
    assert response.status_code == 200
    assert response.json["vertexRgb"] == [[10, 20, 30], [40, 50, 60], [70, 80, 90]]
    assert response.json["sourceSha256"] == sha256(raw).hexdigest()
    assert response.json["physicallyValidated"] is False
    base = import_club_mesh_candidate(raw, "ply")
    appearance = import_club_mesh_candidate(raw, "ply", visual_colors=True)
    assert base.geometry == appearance.geometry
    assert base.source_sha256 == appearance.source_sha256
    assert base.preview_rgb is None


def test_unrecognized_ply_color_encodings_do_not_change_mesh_support(preview_client):
    header = PLY_FORMAT.format(format="ascii").replace("property uchar red", "property float red").encode()
    raw = header + b"30 0 0.1 0 20 0\n60 2 0.4 0 50 0\n90 0 0.7 3 80 0\n3 0 1 2\n"
    response = preview_client.post(ROUTE.replace("format=obj", "format=ply"), data=raw, headers=SETUP)
    assert response.status_code == 200
    assert "vertexRgb" not in response.json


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
