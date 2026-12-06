"""Review a transient Studio surface candidate without registering it."""

import re
from math import dist, isclose, isfinite

from .club_mesh_face_geometry import MeshFaceAxes, estimate_mesh_face_geometry
from .club_mesh_scale_review import _span
from .club_studio_outline import review_studio_outline

_FIT_MAX = 32
_CHECK_MAX = 16
_OUTLINE_MAX = 24
_FACE_FIELDS = {"axes", "fit", "held_out", "scale", "surface", "confirmed_review"}


def _xyz(value):
    if not isinstance(value, list) or len(value) != 3 or any(
        type(axis) not in (int, float) or abs(axis) > 1e9 or not isfinite(axis)
        for axis in value
    ):
        raise ValueError("Expected finite source-space XYZ points")
    return tuple(value)


def _points(value, min_count, max_count):
    if not isinstance(value, list) or not min_count <= len(value) <= max_count:
        raise ValueError("Place at least eight fit points and four separate held-out points")
    return [_xyz(point) for point in value]


def _axes(value, handedness):
    if not isinstance(value, dict) or set(value) != {"centre", "toe", "top", "view_outward"}:
        raise ValueError("Identify face centre, toe and top, and confirm the strike side")
    centre, toe, top, direction = (
        _xyz(value[key]) for key in ("centre", "toe", "top", "view_outward")
    )
    if not isclose(dist((0, 0, 0), direction), 1, abs_tol=1e-6):
        raise ValueError("Confirm a unit outward viewing direction")
    toe_span = dist(centre, toe)
    outward = tuple(axis + vector * toe_span for axis, vector in zip(centre, direction))
    return MeshFaceAxes(centre, toe, top, outward, handedness)


def _scale_spans(value):
    if not isinstance(value, dict) or set(value) != {
        "reference", "check", "max_error_mm", "confirmed_readings",
    } or value["confirmed_readings"] is not True:
        raise ValueError("A confirmed two-span scale review is required")
    reference, check = _span(value["reference"]), _span(value["check"])
    if len(set(reference.endpoints + check.endpoints)) != 4:
        raise ValueError("Select four distinct source points for the two spans")
    return reference, check


def _outline_input(value):
    if not isinstance(value, dict) or set(value) != {"source_sha256", "perimeter"}:
        raise ValueError("A current mesh digest and manually picked perimeter are required")
    digest, raw_points = value["source_sha256"], value["perimeter"]
    if not isinstance(digest, str) or re.fullmatch(r"[a-f0-9]{64}", digest) is None:
        raise ValueError("A current mesh SHA-256 is required")
    if not isinstance(raw_points, list) or not 4 <= len(raw_points) <= _OUTLINE_MAX:
        raise ValueError("Pick 4 to 24 separate perimeter points in order")
    return digest, [_xyz(point) for point in raw_points]


def review_club_studio_face(data):
    """Reuse the bounded face candidate solver and expose only review data."""
    if set(data) - {"outline", "face_handedness"} != _FACE_FIELDS:
        raise ValueError("Axis, measured scale and separate surface picks are required")
    if data["confirmed_review"] is not True:
        raise ValueError("Confirm the face side and the separation of held-out points")
    handedness = data.get("face_handedness")
    if "face_handedness" in data and handedness not in ("left", "right"):
        raise ValueError("Choose left or right physical club handedness")
    axes = _axes(data["axes"], handedness)
    fit = _points(data["fit"], 8, _FIT_MAX)
    held = _points(data["held_out"], 4, _CHECK_MAX)
    reference, check = _scale_spans(data["scale"])
    used = (axes.origin_xyz, axes.toe_xyz, axes.crown_xyz, *reference.endpoints, *check.endpoints)
    if set(held).intersection(used):
        raise ValueError("Held-out points cannot also define axes or scale")
    result = estimate_mesh_face_geometry(
        fit, held, axes=axes, reference_span=reference, check_span=check,
        surface=data["surface"], max_error_mm=data["scale"]["max_error_mm"],
    )
    reply = {
        "surface": result.surface,
        "axes_in_source_coordinates": result.model_to_face_after_scaling.rotation.tolist(),
        "fit_count": len(fit),
        "held_out_count": len(held),
        "fit_rms_mm": result.fit_rms_mm,
        "held_out_max_error_mm": result.held_out_max_error_mm,
        "bulge_radius_mm": result.bulge_radius_mm,
        "roll_radius_mm": result.roll_radius_mm,
        "max_error_mm": float(data["scale"]["max_error_mm"]),
        "physically_validated": False,
    }
    if handedness:
        rigid_x = result.model_to_face_after_scaling.rotation[0]
        reply["anatomical_toe_in_source_coordinates"] = (
            -rigid_x if handedness == "right" else rigid_x
        ).tolist()
    if "outline" in data:
        digest, perimeter = _outline_input(data["outline"])
        if set(perimeter).intersection(fit + held):
            raise ValueError("Perimeter points cannot also be fit or held-out points")
        reply["outline_review"] = {
            **review_studio_outline(result, perimeter, fit + held, reply["max_error_mm"]),
            "source_sha256": digest,
            "vertex_count": len(perimeter),
            "proposed_centre_source_xyz": list(axes.origin_xyz),
            "surface": result.surface,
            "physically_validated": False,
        }
    return reply, 200, {"Cache-Control": "no-store"}
