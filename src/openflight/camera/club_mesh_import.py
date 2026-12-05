"""Decode bounded static OBJ/STL/PLY triangle geometry from local bytes.

OBJ: Cartesian vertices and triangular faces, including relative indices.
STL: ASCII or little-endian binary, one geometry, no attribute payloads.
PLY: ASCII or binary either endian; vertex scalars (including x/y/z)
followed by triangular vertex_indices faces. Other elements are unsupported.

These formats do not standardize a length unit. Coordinates stay unscaled,
and parsing establishes neither a measured club nor camera registration.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from io import BytesIO
from math import isfinite
from struct import Struct
from typing import Literal

MAX_MESH_BYTES = 8 * 1024 * 1024
MAX_VERTICES = 100_000
MAX_TRIANGLES = 100_000
MAX_COORDINATE = 1e12
_MAX_LINE = 4096
_MAX_PLY_HEADER = 8192
_MAX_PLY_PROPERTIES = 16
Point3 = tuple[float, float, float]
Triangle = tuple[int, int, int]
MeshUnits = Literal["unknown", "metres"]
VertexRgb = tuple[int, int, int]


@dataclass(frozen=True)
class TriangleMesh:
    """Static triangle geometry in source coordinates, not physical calibration."""

    vertices: tuple[Point3, ...]
    triangles: tuple[Triangle, ...]
    source_format: str
    units: MeshUnits


def _point(values: Iterable[float | str]) -> Point3:
    x, y, z = (float(value) for value in values)
    if not all(isfinite(value) and abs(value) <= MAX_COORDINATE for value in (x, y, z)):
        raise ValueError("mesh coordinate is nonfinite or out of bounds")
    return x, y, z


def _triangle(indices: Iterable[int], vertices: list[Point3]) -> Triangle:
    i, j, k = indices
    if not all(
        isinstance(index, int) and not isinstance(index, bool) and 0 <= index < len(vertices)
        for index in (i, j, k)
    ):
        raise ValueError("triangle index is out of bounds")
    ax, ay, az = vertices[i]
    bx, by, bz = vertices[j]
    cx, cy, cz = vertices[k]
    u, v, w = bx - ax, by - ay, bz - az
    x, y, z = cx - ax, cy - ay, cz - az
    if not any((v * z - w * y, w * x - u * z, u * y - v * x)):
        raise ValueError("degenerate triangle")
    return i, j, k


def validated_triangle_mesh(
    vertices: Iterable[Iterable[float]],
    triangles: Iterable[Iterable[int]],
    *,
    source_format: str,
    units: MeshUnits = "unknown",
) -> TriangleMesh:
    """Validate shared counts, dimensions, indices and finite nonzero-area geometry."""
    if units not in {"unknown", "metres"}:
        raise ValueError("unsupported mesh unit")
    points: list[Point3] = []
    faces: list[Triangle] = []
    for vertex in vertices:
        if len(points) == MAX_VERTICES:
            raise ValueError("mesh vertex limit exceeded")
        points.append(_point(vertex))
    for face in triangles:
        if len(faces) == MAX_TRIANGLES:
            raise ValueError("mesh triangle limit exceeded")
        faces.append(_triangle(face, points))
    if not faces:
        raise ValueError("mesh contains no triangles")
    return TriangleMesh(tuple(points), tuple(faces), source_format, units)


def _records(data: bytes, *, obj_comments: bool = False) -> Iterable[list[str]]:
    for raw in BytesIO(data):
        if len(raw) > _MAX_LINE:
            raise ValueError("mesh text line exceeds limit")
        if obj_comments:
            raw = raw.partition(b"#")[0]
        if (fields := raw.decode("ascii").split()):
            yield fields


def _obj_index(field: str, seen_vertices: int) -> int:
    parts = field.split("/")
    if len(parts) > 3 or not parts[0] or not parts[-1]:
        raise ValueError("invalid OBJ face reference")
    if len(parts) > 1 and any(int(item) == 0 for item in parts[1:] if item):
        raise ValueError("invalid OBJ texture/normal reference")
    index = int(parts[0])
    offset = index - 1 if index > 0 else seen_vertices + index
    if not index or not 0 <= offset < seen_vertices:
        raise ValueError("OBJ face references a missing vertex")
    return offset


def _parse_obj(data: bytes) -> TriangleMesh:
    vertices: list[Point3] = []
    triangles: list[Triangle] = []
    for tag, *fields in _records(data, obj_comments=True):
        if tag == "v":
            if len(fields) != 3 or len(vertices) >= MAX_VERTICES:
                raise ValueError("unsupported OBJ vertex or vertex limit exceeded")
            vertices.append(_point(fields))
        elif tag == "f":
            if len(fields) != 3 or len(triangles) >= MAX_TRIANGLES:
                raise ValueError("only OBJ triangles within the limit are supported")
            i, j, k = (_obj_index(value, len(vertices)) for value in fields)
            triangles.append((i, j, k))
        elif tag not in {"vt", "vn", "o", "g", "s", "mtllib", "usemtl"}:
            raise ValueError(f"unsupported OBJ statement: {tag}")
    return validated_triangle_mesh(vertices, triangles, source_format="obj")


_STL_TRIANGLE = Struct("<12fH")
_STL_COUNT = Struct("<I")


def _binary_stl_facets(data: bytes) -> Iterable[tuple[Point3, Point3, Point3]]:
    for values in _STL_TRIANGLE.iter_unpack(memoryview(data)[84:]):
        if values[12] or not all(isfinite(value) for value in values[:3]):
            raise ValueError("unsupported binary STL attributes or nonfinite normal")
        yield _point(values[3:6]), _point(values[6:9]), _point(values[9:12])


def _require_record(
    record: list[str], prefix: list[str], *, trailing: int = 0,
) -> list[str]:
    if len(record) != len(prefix) + trailing or record[:len(prefix)] != prefix:
        raise ValueError("malformed STL facet")
    return record[len(prefix):]


def _ascii_stl_facets(data: bytes) -> Iterable[tuple[Point3, Point3, Point3]]:
    records = iter(_records(data))
    if next(records, [""])[0] != "solid":
        raise ValueError("unrecognized STL encoding or incorrect binary record count")
    for record in records:
        if record[0] == "endsolid":
            if next(records, None) is not None:
                raise ValueError("unexpected data after endsolid")
            return
        _point(_require_record(record, ["facet", "normal"], trailing=3))
        _require_record(next(records, []), ["outer", "loop"])
        a, b, c = (
            _point(_require_record(next(records, []), ["vertex"], trailing=3)) for _ in range(3)
        )
        _require_record(next(records, []), ["endloop"])
        _require_record(next(records, []), ["endfacet"])
        yield a, b, c
    raise ValueError("missing STL endsolid")


def _parse_stl(data: bytes) -> TriangleMesh:
    count = _STL_COUNT.unpack_from(data, 80)[0] if len(data) >= 84 else 0
    if len(data) == 84 + _STL_TRIANGLE.size * count:
        if count > MAX_TRIANGLES:
            raise ValueError("STL triangle limit exceeded")
        facets = _binary_stl_facets(data)
    else:
        facets = _ascii_stl_facets(data)
    vertex_indices: dict[Point3, int] = {}
    triangles: list[Triangle] = []
    for a, b, c in facets:
        i, j, k = (vertex_indices.setdefault(vertex, len(vertex_indices)) for vertex in (a, b, c))
        if len(triangles) >= MAX_TRIANGLES or len(vertex_indices) > MAX_VERTICES:
            raise ValueError("STL geometry limit exceeded")
        triangles.append((i, j, k))
    return validated_triangle_mesh(vertex_indices, triangles, source_format="stl")


_PLY_CODES = {
    "char": "b", "int8": "b", "uchar": "B", "uint8": "B",
    "short": "h", "int16": "h", "ushort": "H", "uint16": "H",
    "int": "i", "int32": "i", "uint": "I", "uint32": "I",
    "float": "f", "float32": "f", "double": "d", "float64": "d",
}
_PLY_FORMATS = {"ascii": "", "binary_little_endian": "<", "binary_big_endian": ">"}


@dataclass(frozen=True)
class _PlyHeader:
    endian: str
    vertex_count: int
    triangle_count: int
    coordinates: tuple[int, int, int]
    color_channels: tuple[int, int, int] | None
    vertex_format: str
    face_format: str


def _ply_header(raw: bytes) -> _PlyHeader:
    records = iter(record for record in _records(raw) if record[0] not in {"comment", "obj_info"})
    if next(records, []) != ["ply"]:
        raise ValueError("missing PLY signature")
    spec = next(records, [])
    if len(spec) != 3 or spec[0] != "format" or spec[1] not in _PLY_FORMATS or spec[2] != "1.0":
        raise ValueError("unsupported PLY format")
    vertex_spec = next(records, [])
    if len(vertex_spec) != 3 or vertex_spec[:2] != ["element", "vertex"]:
        raise ValueError("PLY must begin with a vertex element")
    vertex_count = int(vertex_spec[2])
    columns: dict[str, str] = {}
    while (record := next(records, [])) and record[0] == "property":
        if len(record) != 3 or record[1] not in _PLY_CODES or record[2] in columns:
            raise ValueError("unsupported or repeated PLY vertex property")
        columns[record[2]] = _PLY_CODES[record[1]]
    if not {"x", "y", "z"} <= columns.keys() or len(columns) > _MAX_PLY_PROPERTIES:
        raise ValueError("missing XYZ or too many PLY vertex properties")
    if len(record) != 3 or record[:2] != ["element", "face"]:
        raise ValueError("expected PLY face element after vertices")
    triangle_count = int(record[2])
    if not 0 < vertex_count <= MAX_VERTICES or not 0 < triangle_count <= MAX_TRIANGLES:
        raise ValueError("invalid PLY mesh counts")
    face = next(records, [])
    if len(face) != 5 or face[:2] != ["property", "list"] or face[4] not in {
        "vertex_index", "vertex_indices",
    }:
        raise ValueError("unsupported PLY face property")
    count_type, index_type = (_PLY_CODES.get(token) for token in face[2:4])
    if count_type not in {"b", "B", "h", "H", "i", "I"} or index_type not in {
        "b", "B", "h", "H", "i", "I",
    } or next(records, None) is not None:
        raise ValueError("unsupported PLY face records")
    keys = list(columns)
    colors = ("red", "green", "blue")
    return _PlyHeader(
        _PLY_FORMATS[spec[1]], vertex_count, triangle_count,
        (keys.index("x"), keys.index("y"), keys.index("z")),
        (keys.index("red"), keys.index("green"), keys.index("blue"))
        if all(columns.get(channel) == "B" for channel in colors) else None,
        "".join(columns.values()), count_type + index_type * 3,
    )


def _ply_scalar(code: str, token: str) -> float | int:
    value = float(token) if code in "fd" else int(token)
    if code not in "fd":
        bits = 8 * Struct("<" + code).size
        minimum, maximum = ((0, 2 ** bits - 1) if code.isupper()
                            else (-(2 ** (bits - 1)), 2 ** (bits - 1) - 1))
        if not minimum <= value <= maximum:
            raise ValueError("ASCII PLY integer property out of bounds")
    elif not isfinite(value):
        raise ValueError("nonfinite ASCII PLY scalar")
    return value


def _ply_ascii_row(records: Iterator[list[str]], fmt: str) -> tuple[float | int, ...]:
    row = next(records, [])
    if len(row) != len(fmt):
        raise ValueError("incorrect ASCII PLY record width")
    return tuple(_ply_scalar(code, token) for code, token in zip(fmt, row))


def _parse_ply(data: bytes, *, include_rgb=False) -> tuple[TriangleMesh, tuple[VertexRgb, ...] | None]:
    raw_header = data[:_MAX_PLY_HEADER]
    eol = b"\r\n" if raw_header.startswith(b"ply\r\n") else b"\n"
    header, delimiter, _ = raw_header.partition(eol + b"end_header" + eol)
    if not delimiter:
        raise ValueError("missing or oversized PLY header")
    spec = _ply_header(header)
    offset = len(header) + len(delimiter)
    if spec.endian:
        vertex_struct = Struct(spec.endian + spec.vertex_format)
        face_struct = Struct(spec.endian + spec.face_format)
        face_offset = offset + spec.vertex_count * vertex_struct.size
        if len(data) != face_offset + spec.triangle_count * face_struct.size:
            raise ValueError("incorrect binary PLY payload length for triangles")
        vertex_rows = vertex_struct.iter_unpack(memoryview(data)[offset:face_offset])
        face_rows = face_struct.iter_unpack(memoryview(data)[face_offset:])
    else:
        records = iter(_records(data[offset:]))
        vertex_rows = [
            _ply_ascii_row(records, spec.vertex_format) for _ in range(spec.vertex_count)
        ]
        face_rows = [_ply_ascii_row(records, spec.face_format) for _ in range(spec.triangle_count)]
        if next(records, None) is not None:
            raise ValueError("unexpected ASCII PLY records")
    x, y, z = spec.coordinates
    vertex_rgb = None
    if include_rgb and spec.color_channels is not None:
        r, g, b = spec.color_channels
        rgb = []
        positions = []
        for row in vertex_rows:
            positions.append((row[x], row[y], row[z]))
            rgb.append((row[r], row[g], row[b]))
        vertices = positions
        vertex_rgb = tuple(rgb)
    else:
        vertices = ((row[x], row[y], row[z]) for row in vertex_rows)
    triangles = []
    for count, i, j, k in face_rows:
        if count != 3:
            raise ValueError("PLY only supports triangular faces")
        triangles.append((i, j, k))
    return validated_triangle_mesh(vertices, triangles, source_format="ply"), vertex_rgb


def _check_mesh_bytes(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_MESH_BYTES:
        raise ValueError("mesh input must be nonempty bytes within the size limit")


def parse_club_ply_preview(data: bytes) -> tuple[TriangleMesh, tuple[VertexRgb, ...] | None]:
    """Return optional native 8-bit RGB separately from source-space geometry."""
    _check_mesh_bytes(data)
    return _parse_ply(data, include_rgb=True)


def parse_club_mesh(data: bytes, source_format: str) -> TriangleMesh:
    """Parse bytes with an explicit format; no files, textures or URLs are opened."""
    _check_mesh_bytes(data)
    normalized = source_format.lower()
    if normalized == "ply":
        return _parse_ply(data)[0]
    parser = {"obj": _parse_obj, "stl": _parse_stl}.get(normalized)
    if parser is None:
        raise ValueError("unsupported mesh format")
    return parser(data)
