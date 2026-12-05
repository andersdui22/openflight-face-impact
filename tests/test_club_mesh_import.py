"""Static triangle import tests using in-memory synthetic data only."""

import struct

import pytest

from openflight.camera import club_mesh_import as meshes

POINTS = ((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 3.0, 0.0))
TRIANGLES = ((0, 1, 2),)
OBJ = b"v 0 0 0\nv 2 0 0\nv 0 3 0\nf 1 2 3\n"
STL = (
    b"solid synthetic\nfacet normal 0 0 1\nouter loop\n"
    b"vertex 0 0 0\nvertex 2 0 0\nvertex 0 3 0\nendloop\nendfacet\nendsolid synthetic\n"
)


def _binary_stl(*, attribute=0, count=1):
    return (
        b"solid can be binary".ljust(80, b"\0")
        + struct.pack("<I", count)
        + struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 2, 0, 0, 0, 3, 0, attribute)
    )


def _ply_header(encoding="ascii", vertex_count=3):
    return (
        f"ply\nformat {encoding} 1.0\ncomment triangle\nelement vertex {vertex_count}\n"
        "property float z\nproperty double y\nproperty uchar confidence\nproperty float x\n"
        "element face 1\nproperty list uchar int vertex_indices\nend_header\n"
    ).encode()


def _binary_ply(endian):
    fmt = "binary_little_endian" if endian == "<" else "binary_big_endian"
    vertices = b"".join(struct.pack(endian + "fdBf", z, y, 250, x) for x, y, z in POINTS)
    return _ply_header(fmt) + vertices + struct.pack(endian + "Biii", 3, 0, 1, 2)


_ASCII_PLY_BODY = b"0 0 1 0\n0 0 2 2\n0 3 3 0\n3 0 1 2\n"
PLY = _ply_header() + _ASCII_PLY_BODY


@pytest.mark.parametrize(
    ("source_format", "data"),
    [
        ("obj", OBJ), ("stl", STL), ("stl", _binary_stl()), ("ply", PLY),
        ("ply", _binary_ply("<")), ("ply", _binary_ply(">")),
        ("ply", PLY.replace(b"\n", b"\r\n")),
    ],
)
def test_supported_triangle_formats_keep_unscaled_geometry(source_format, data):
    """Decode each supported variant without asserting physical scale."""
    mesh = meshes.parse_club_mesh(data, source_format)
    assert mesh == meshes.TriangleMesh(POINTS, TRIANGLES, source_format, "unknown")


def test_obj_uses_relative_vertices_but_does_not_open_materials():
    """Material names and UV references have no effect on geometry."""
    data = (
        b"mtllib https://invalid.example/ignored.mtl\nusemtl ignored\n"
        b"v 0 0 0\nv 2 0 0\nv 0 3 0\nf -3/1/1 -2//1 -1/2 # comments are ignored\n"
    )
    mesh = meshes.parse_club_mesh(data, "OBJ")
    assert mesh.vertices == POINTS
    assert mesh.triangles == TRIANGLES


def test_stl_reuses_only_exact_coordinate_matches():
    """STL vertex reuse must not weld nearby coordinates."""
    data = STL.replace(
        b"endsolid synthetic\n",
        b"facet normal 0 0 -1\nouter loop\nvertex 0 0 0\nvertex 0 3 0\n"
        b"vertex 2 0 0.001\nendloop\nendfacet\nendsolid synthetic\n",
    )
    mesh = meshes.parse_club_mesh(data, "stl")
    assert len(mesh.vertices) == 4
    assert mesh.triangles == ((0, 1, 2), (0, 2, 3))


@pytest.mark.parametrize(
    ("source_format", "data"),
    [
        ("obj", b""),
        ("ply", b"ply\n"),
        ("obj", OBJ.replace(b"f 1 2 3", b"f 1 2 3 1")),
        ("obj", OBJ.replace(b"f 1 2 3", b"f 1 2 4")),
        ("obj", OBJ.replace(b"f 1 2 3", b"f 1 3 3")),
        ("obj", OBJ.replace(b"f 1 2 3", b"f 0 2 3")),
        ("obj", OBJ.replace(b"v 2", b"v nan")),
        ("obj", OBJ.replace(b"v 2", b"v 1e100")),
        ("obj", OBJ + b"curv 0 1 1 2 3\n"),
        ("stl", _binary_stl(attribute=1)),
        ("stl", _binary_stl(count=2)),
        ("stl", _binary_stl()[:-1]),
        ("stl", STL.replace(b"endfacet\n", b"")),
        ("stl", STL + b"solid second\nendsolid second\n"),
        ("ply", PLY + b"3 0 1 2\n"),
        ("ply", PLY.replace(b"3 0 1 2", b"4 0 1 2")),
        ("ply", PLY.replace(b"3 0 1 2", b"3 0 1 -2")),
        ("ply", PLY.replace(b"0 0 1 0", b"0 0 256 0")),
        ("ply", PLY.replace(b"0 0 1 0", b"inf 0 1 0")),
        ("ply", _ply_header(vertex_count=0xFFFFFFFF) + _ASCII_PLY_BODY),
        ("ply", _binary_ply(">")[:-4]),
        ("ply", _binary_ply("<") + b"\0"),
        ("unknown", OBJ),
    ],
)
def test_malformed_unsupported_or_nonfinite_input_fails_without_geometry(source_format, data):
    """Reject malformed or unsupported geometry rather than returning a partial mesh."""
    with pytest.raises(ValueError):
        meshes.parse_club_mesh(data, source_format)


def test_enforces_byte_record_and_element_limits(monkeypatch):
    """The importer enforces application size caps, using tiny stand-in limits here."""
    monkeypatch.setattr(meshes, "MAX_MESH_BYTES", len(OBJ))
    with pytest.raises(ValueError, match="size limit"):
        meshes.parse_club_mesh(OBJ + b"#", "obj")
    monkeypatch.setattr(meshes, "MAX_MESH_BYTES", 10_000)
    with pytest.raises(ValueError, match="line exceeds"):
        meshes.parse_club_mesh(b"#" * 5000 + b"\n" + OBJ, "obj")
    monkeypatch.setattr(meshes, "MAX_VERTICES", 2)
    with pytest.raises(ValueError, match="vertex limit"):
        meshes.parse_club_mesh(OBJ, "obj")
    with pytest.raises(ValueError, match="geometry limit"):
        meshes.parse_club_mesh(STL, "stl")
    monkeypatch.setattr(meshes, "MAX_VERTICES", 3)
    monkeypatch.setattr(meshes, "MAX_TRIANGLES", 1)
    with pytest.raises(ValueError, match="triangle"):
        meshes.parse_club_mesh(OBJ + b"f 3 1 2\n", "obj")


def test_shared_validator_rejects_collinear_geometry_and_noninteger_indices():
    """The shared geometry validator enforces count, type and area invariants."""
    with pytest.raises(ValueError, match="degenerate"):
        meshes.validated_triangle_mesh(
            ((0, 1, 2), (0, 2, 4), (0, 3, 6)), TRIANGLES, source_format="fixture",
        )
    with pytest.raises(ValueError, match="index"):
        meshes.validated_triangle_mesh(POINTS, ((False, 1, 2),), source_format="fixture")


def test_common_import_keeps_source_identity_and_no_assumed_physical_units():
    from hashlib import sha256

    from openflight.camera.club_mesh_candidate import import_club_mesh_candidate

    source = b"v 4 2 -1\nv 5 2 -1\nv 4 4 -1\nf 1 2 3\n"
    result = import_club_mesh_candidate(source, ".OBJ")
    assert result.source_sha256 == sha256(source).hexdigest()
    assert result.geometry.units == "unknown" and not result.physically_validated
    assert result.minimum_xyz == (4, 2, -1) and result.maximum_xyz == (5, 4, -1)
