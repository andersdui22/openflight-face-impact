"""Read embedded glTF 2.0 static triangle geometry without external resources."""

import base64
import binascii
import json
import math
import struct
from functools import lru_cache

from .club_mesh_import import (
    MAX_MESH_BYTES,
    MAX_TRIANGLES,
    MAX_VERTICES,
    validated_triangle_mesh,
)

_IDENTITY = ((1., 0., 0., 0.), (0., 1., 0., 0.),
             (0., 0., 1., 0.), (0., 0., 0., 1.))
_DATA_PREFIXES = ("data:application/octet-stream;base64,", "data:application/gltf-buffer;base64,")
_INDEX_CODES = {5121: "B", 5123: "H", 5125: "I"}


def _object(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid glTF object")
    return value


def _list(obj, name):
    value = obj.get(name, [])
    if not isinstance(value, list):
        raise ValueError(f"Invalid glTF {name}")
    return value


def _uint(value, limit, field):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= limit:
        raise ValueError(f"Invalid glTF {field}")
    return value


def _at(values, index, field):
    return _object(values[_uint(index, len(values) - 1, field)])


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate glTF JSON field")
        result[key] = value
    return result


def _reject_json_constant(value):
    raise ValueError(f"Invalid glTF JSON constant {value}")


def _document_bytes(data, file_format):
    if file_format == "gltf":
        return data, None
    if file_format != "glb" or len(data) < 20:
        raise ValueError("Invalid GLB header")
    magic, version, declared = struct.unpack_from("<4sII", data)
    if magic != b"glTF" or version != 2 or declared != len(data):
        raise ValueError("Invalid GLB magic, version or length")
    json_length, kind = struct.unpack_from("<I4s", data, 12)
    end = 20 + json_length
    if kind != b"JSON" or json_length % 4 or end > len(data):
        raise ValueError("Invalid GLB JSON chunk")
    if end == len(data):
        return data[20:end], None
    if len(data) - end < 8:
        raise ValueError("Truncated GLB BIN chunk")
    bin_length, kind = struct.unpack_from("<I4s", data, end)
    if kind != b"BIN\0" or bin_length % 4 or end + 8 + bin_length != len(data):
        raise ValueError("Invalid or unsupported GLB chunk")
    return data[20:end], data[end + 8:]


def _buffers(document, bin_chunk):
    result = []
    remaining = MAX_MESH_BYTES
    for index, value in enumerate(_list(document, "buffers")):
        row = _object(value)
        length = _uint(row.get("byteLength"), remaining, "buffer length")
        if not length:
            raise ValueError("glTF buffers must not be empty")
        uri = row.get("uri")
        if not isinstance(uri, str):
            if uri is not None or index or bin_chunk is None:
                raise ValueError("Missing embedded glTF buffer")
            if not length <= len(bin_chunk) <= length + 3 or any(bin_chunk[length:]):
                raise ValueError("Invalid GLB buffer length or padding")
            data = bin_chunk[:length]
        else:
            prefix = next((p for p in _DATA_PREFIXES if uri.startswith(p)), None)
            if not prefix:
                raise ValueError("External or unsupported glTF buffer URI")
            try:
                encoded = uri[len(prefix):]
                if len(encoded) != (length + 2) // 3 * 4:
                    raise ValueError("Embedded glTF buffer length mismatch")
                data = base64.b64decode(encoded, validate=True)
            except (binascii.Error, UnicodeError) as error:
                raise ValueError("Invalid embedded glTF base64 buffer") from error
            if len(data) != length:
                raise ValueError("Embedded glTF buffer length mismatch")
        result.append(data)
        remaining -= length
    if bin_chunk is not None and (not result or "uri" in document["buffers"][0]):
        raise ValueError("Unbound GLB BIN chunk")
    return result


class _Geometry:
    """Read tightly bounded static mesh accessors and primitives."""

    def __init__(self, document, bin_chunk):
        self.buffers = _buffers(document, bin_chunk)
        self.views = _list(document, "bufferViews")
        self.accessors = _list(document, "accessors")
        self.meshes = _list(document, "meshes")
        self.materials = _list(document, "materials")

    def accessor(self, index, *, position):
        """Decode finite-bounded POSITION or triangle-index data from one view."""
        row = _at(self.accessors, index, "accessor index")
        if "sparse" in row or row.get("normalized", False) is not False:
            raise ValueError("Sparse and normalized glTF accessors are unsupported")
        code = _uint(row.get("componentType"), 5126, "accessor component type")
        if position and code == 5126 and row.get("type") == "VEC3":
            layout, component = "<fff", 4
        elif (not position and isinstance(code, int) and not isinstance(code, bool)
              and code in _INDEX_CODES and row.get("type") == "SCALAR"):
            layout = "<" + _INDEX_CODES[code]
            component = struct.calcsize(layout)
        else:
            raise ValueError("Unsupported glTF position or index accessor type")
        count = _uint(
            row.get("count"), MAX_VERTICES if position else 3 * MAX_TRIANGLES,
            "accessor count",
        )
        view = _at(self.views, row.get("bufferView"), "buffer view index")
        source = self.buffers[_uint(view.get("buffer"), len(self.buffers) - 1, "buffer index")]
        start = _uint(view.get("byteOffset", 0), len(source), "view offset")
        length = _uint(view.get("byteLength"), len(source) - start, "view size")
        offset = _uint(row.get("byteOffset", 0), length, "accessor offset")
        size = struct.calcsize(layout)
        stride = _uint(view.get("byteStride", size), 252, "accessor stride")
        if stride < size or not count or offset + (count - 1) * stride + size > length:
            raise ValueError("Invalid glTF accessor bounds or stride")
        if offset % component or (start + offset) % component:
            raise ValueError("Invalid glTF accessor alignment")
        if "byteStride" in view and (not position or stride % 4):
            raise ValueError("Invalid glTF accessor interleaving")
        unpack = struct.Struct(layout).unpack_from
        return [unpack(source, start + offset + i * stride) for i in range(count)]

    def mesh(self, index):
        """Decode one static triangle mesh within global-size limits."""
        mesh = _at(self.meshes, index, "mesh index")
        if "weights" in mesh:
            raise ValueError("glTF morph targets are unsupported")
        vertices, triangles = [], []
        for value in _list(mesh, "primitives"):
            row = _object(value)
            if _uint(row.get("mode", 4), 6, "primitive mode") != 4 or "targets" in row:
                raise ValueError("Only static glTF TRIANGLES primitives are supported")
            if "material" in row:
                _at(self.materials, row["material"], "material index")
            attributes = _object(row.get("attributes"))
            if "JOINTS_0" in attributes or "WEIGHTS_0" in attributes:
                raise ValueError("glTF skinning is unsupported")
            points = self.accessor(attributes.get("POSITION"), position=True)
            indices = (
                [i[0] for i in self.accessor(row["indices"], position=False)]
                if "indices" in row else list(range(len(points)))
            )
            if len(indices) % 3 or any(i >= len(points) for i in indices):
                raise ValueError("Invalid glTF triangle indices")
            if len(vertices) + len(points) > MAX_VERTICES or (
                len(triangles) + len(indices) // 3 > MAX_TRIANGLES
            ):
                raise ValueError("glTF mesh exceeds geometry limits")
            base = len(vertices)
            vertices.extend(points)
            triangles.extend(
                tuple(base + x for x in indices[i:i + 3]) for i in range(0, len(indices), 3)
            )
        return vertices, triangles


def _vector(value, length):
    if not isinstance(value, list) or len(value) != length:
        raise ValueError("Invalid glTF transform vector")
    if any(isinstance(v, bool) or not isinstance(v, (int, float))
           or not -1e12 <= v <= 1e12 for v in value):
        raise ValueError("Invalid glTF transform component")
    return tuple(map(float, value))


def _trs(node):
    x, y, z, w = _vector(node.get("rotation", [0, 0, 0, 1]), 4)
    if abs(x*x + y*y + z*z + w*w - 1) > 1e-4:
        raise ValueError("glTF rotation quaternion must be unit length")
    scale = _vector(node.get("scale", [1, 1, 1]), 3)
    location = _vector(node.get("translation", [0, 0, 0]), 3)
    rotation = (
        (1 - 2*(y*y + z*z), 2*(x*y - z*w), 2*(x*z + y*w)),
        (2*(x*y + z*w), 1 - 2*(x*x + z*z), 2*(y*z - x*w)),
        (2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*(x*x + y*y)),
    )
    return tuple(
        tuple(r * s for r, s in zip(row, scale)) + (v,) for row, v in zip(rotation, location)
    ) + (_IDENTITY[3],)


def _node_matrix(node):
    if "matrix" not in node:
        return _trs(node)
    if {"rotation", "scale", "translation"} & node.keys():
        raise ValueError("glTF node cannot specify both matrix and TRS")
    components = _vector(node["matrix"], 16)
    result = tuple(tuple(components[c*4 + r] for c in range(4)) for r in range(4))
    if result[3] != _IDENTITY[3]:
        raise ValueError("glTF node matrix must be affine")
    return result


def _compose(left, right):
    cols = tuple(zip(*right))
    return tuple(tuple(sum(x*y for x, y in zip(row, col)) for col in cols) for row in left)


def _mirrored(matrix):
    a, b, c = (row[:3] for row in matrix[:3])
    norms = [math.hypot(*row) for row in (a, b, c)]
    if not all(map(math.isfinite, norms)) or min(norms) == 0:
        raise ValueError("glTF node transform is nonfinite or singular")
    a, b, c = [[v / n for v in row] for row, n in zip((a, b, c), norms)]
    determinant = (a[0]*(b[1]*c[2] - b[2]*c[1]) + a[1]*(b[2]*c[0] - b[0]*c[2])
                   + a[2]*(b[0]*c[1] - b[1]*c[0]))
    if abs(determinant) < 1e-10:
        raise ValueError("glTF node transform is singular")
    return determinant < 0


def _scene_geometry(document, geometry):
    nodes = _list(document, "nodes")
    scenes = _list(document, "scenes")
    if len(scenes) != 1 and "scene" not in document:
        raise ValueError("glTF needs one scene or an explicit default scene")
    scene = _at(scenes, document.get("scene", 0), "default scene")
    roots = _list(scene, "nodes")
    if len(roots) > 10000:
        raise ValueError("glTF scene exceeds node limits")
    stack = [(index, _IDENTITY, 0) for index in reversed(roots)]
    visited = set()
    vertices, triangles = [], []
    cached_mesh = lru_cache(maxsize=8)(geometry.mesh)
    while stack:
        index, parent, depth = stack.pop()
        index = _uint(index, len(nodes) - 1, "node index")
        if depth > 64 or index in visited or len(visited) >= 10000:
            raise ValueError("Unsupported glTF scene cycle, shared node or excessive nesting")
        visited.add(index)
        node = _at(nodes, index, "node index")
        if "skin" in node or "weights" in node or "EXT_mesh_gpu_instancing" in _object(
            node.get("extensions", {})
        ):
            raise ValueError("glTF skinning, morphing and GPU instancing are unsupported")
        matrix = _compose(parent, _node_matrix(node))
        flip = _mirrored(matrix)
        if "mesh" in node:
            mesh_index = _uint(node["mesh"], len(geometry.meshes) - 1, "mesh index")
            points, faces = cached_mesh(mesh_index)
            if (len(vertices) + len(points) > MAX_VERTICES
                    or len(triangles) + len(faces) > MAX_TRIANGLES):
                raise ValueError("glTF scene exceeds geometry limits")
            base = len(vertices)
            vertices.extend(
                tuple(sum(x*y for x, y in zip(row, (*point, 1.))) for row in matrix[:3])
                for point in points
            )
            triangles.extend(
                (a + base, c + base, b + base) if flip else (a + base, b + base, c + base)
                for a, b, c in faces
            )
        children = _list(node, "children")
        if len(visited) + len(stack) + len(children) > 10000:
            raise ValueError("glTF scene exceeds node limits")
        stack.extend((child, matrix, depth + 1) for child in reversed(children))
    return vertices, triangles


def parse_gltf(data: bytes, *, format: str):  # pylint: disable=redefined-builtin
    """Read GLB 2.0 or glTF 2.0 with embedded buffers, geometry only.

    The chosen scene is flattened in glTF coordinates and declared metres.
    No textures, appearance, animations, skinning, morphs, sparse accessors,
    GPU instancing, required extensions or external dependencies are resolved.
    """
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_MESH_BYTES:
        raise ValueError("glTF file exceeds the allowed size or is empty")
    json_data, bin_chunk = _document_bytes(data, format)
    try:
        document = _object(json.loads(
            json_data.decode("utf-8"), object_pairs_hook=_unique_pairs,
            parse_constant=_reject_json_constant,
        ))
    except (UnicodeError, RecursionError, json.JSONDecodeError) as error:
        raise ValueError("Invalid glTF JSON") from error
    asset = _object(document.get("asset"))
    if asset.get("version") != "2.0" or asset.get("minVersion", "2.0") != "2.0":
        raise ValueError("Only glTF 2.0 is supported")
    if any(_list(document, field) for field in ("extensionsRequired", "skins", "animations")):
        raise ValueError("Required glTF extensions, skins or animations are unsupported")
    vertices, triangles = _scene_geometry(document, _Geometry(document, bin_chunk))
    return validated_triangle_mesh(vertices, triangles, source_format=format, units="metres")
