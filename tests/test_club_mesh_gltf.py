"""Static embedded glTF parser tests with synthetic triangles only."""

import base64
import json
import math
import struct
from copy import deepcopy

import pytest

from openflight.camera.club_mesh_gltf import parse_gltf

POINTS = ((0., 0., 0.), (1., 0., 0.), (0., 1., 0.))


def _doc(*, embedded=True, stride=0, indices=(0, 1, 2)):
    layout = "<3f4x" if stride else "<3f"
    vbuf = b"".join(struct.pack(layout, *p) for p in POINTS)
    binary = vbuf + struct.pack("<3H", *indices)
    buffer = {"byteLength": len(binary)}
    if embedded:
        buffer["uri"] = "data:application/octet-stream;base64," + base64.b64encode(binary).decode()
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "buffers": [buffer],
        "bufferViews": [
            {"buffer": 0, "byteLength": len(vbuf)},
            {"buffer": 0, "byteOffset": len(vbuf), "byteLength": 6},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
    }
    if stride:
        doc["bufferViews"][0]["byteStride"] = stride
    return doc, binary


def _json(document):
    return json.dumps(document).encode()


def _glb(document, binary):
    body = _json(document)
    body += b" " * (-len(body) % 4)
    binary += b"\0" * (-len(binary) % 4)
    return (
        struct.pack("<4sII", b"glTF", 2, 28 + len(body) + len(binary))
        + struct.pack("<I4s", len(body), b"JSON") + body
        + struct.pack("<I4s", len(binary), b"BIN\0") + binary
    )


def test_embedded_gltf_interleaved_and_no_material_fetch():
    doc, _ = _doc(stride=16)
    doc["images"] = [{"uri": "https://example.invalid/never-fetch.png"}]
    doc["textures"] = [{"source": 0}]
    doc["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]
    doc["meshes"][0]["primitives"][0]["material"] = 0
    mesh = parse_gltf(_json(doc), format="gltf")
    assert mesh.vertices == POINTS
    assert mesh.triangles == ((0, 1, 2),)
    assert mesh.units == "metres"
    assert mesh.source_format == "gltf"


def test_glb_composes_child_rotation_parent_translation_and_mirror_winding():
    doc, binary = _doc(embedded=False)
    doc["nodes"] = [
        {"translation": [5, 6, 7], "children": [1]},
        {"mesh": 0, "rotation": [0, 0, 2**-.5, 2**-.5], "scale": [-1, 1, 1]},
    ]
    mesh = parse_gltf(_glb(doc, binary), format="glb")
    assert mesh.vertices[0] == pytest.approx((5, 6, 7))
    assert mesh.vertices[1] == pytest.approx((5, 5, 7))
    assert mesh.vertices[2] == pytest.approx((4, 6, 7))
    assert mesh.triangles == ((0, 2, 1),)


def test_matrix_is_column_major_and_nonindexed_triangles_supported():
    doc, _ = _doc()
    del doc["meshes"][0]["primitives"][0]["indices"]
    doc["nodes"][0]["matrix"] = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 4, 5, 6, 1]
    mesh = parse_gltf(_json(doc), format="gltf")
    assert mesh.vertices == ((4, 5, 6), (5, 5, 6), (4, 6, 6))
    assert mesh.triangles == ((0, 1, 2),)


@pytest.mark.parametrize("uri", ["https://example.invalid/geometry.bin", "geometry.bin", "../mesh.bin"])
def test_never_reads_external_buffers(uri):
    doc, _ = _doc()
    doc["buffers"][0]["uri"] = uri
    with pytest.raises(ValueError, match="External"):
        parse_gltf(_json(doc), format="gltf")


def test_out_of_range_indices_truncation_and_nonfinite_coordinates():
    doc, binary = _doc(embedded=False, indices=(0, 1, 3))
    with pytest.raises(ValueError, match="indices"):
        parse_gltf(_glb(doc, binary), format="glb")
    with pytest.raises(ValueError, match="length"):
        parse_gltf(_glb(doc, binary)[:-1], format="glb")
    doc, binary = _doc(embedded=False)
    binary = struct.pack("<f", math.inf) + binary[4:]
    with pytest.raises(ValueError):
        parse_gltf(_glb(doc, binary), format="glb")
    doc["accessors"][0]["count"] = 4
    with pytest.raises(ValueError, match="bounds"):
        parse_gltf(_glb(doc, binary), format="glb")


@pytest.mark.parametrize(
    ("keys", "error"),
    [
        ({"extensionsRequired": ["KHR_draco_mesh_compression"]}, "extensions"),
        ({"animations": [{}]}, "animations"),
        ({"nodes": [{"mesh": 0, "children": [0]}]}, "cycle"),
        ({"nodes": [{"mesh": 0, "scale": [1, 0, 1]}]}, "singular"),
        ({"meshes": [{"primitives": [{"mode": 5}]}]}, "TRIANGLES"),
    ],
)
def test_unsupported_geometry_modes_fail_closed(keys, error):
    doc, _ = _doc()
    doc.update(deepcopy(keys))
    with pytest.raises(ValueError, match=error):
        parse_gltf(_json(doc), format="gltf")
