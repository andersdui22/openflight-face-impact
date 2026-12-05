"""Transient, unregistered scale review for the protected Club Studio action."""

from .club_mesh_face_geometry import MeasuredMeshSpan, check_measured_mesh_scale


def _span(value):
    if not isinstance(value, dict) or set(value) != {"endpoints", "measured_mm"}:
        raise ValueError("Each span needs two source points and its own measured length")
    ends = value["endpoints"]
    if not isinstance(ends, list) or len(ends) != 2 or any(
        not isinstance(end, list) or len(end) != 3
        or any(type(axis) not in (int, float) for axis in end)
        for end in ends
    ):
        raise ValueError("Each span needs two numerical source-space XYZ points")
    return MeasuredMeshSpan(tuple(map(tuple, ends)), value["measured_mm"])


def review_club_mesh_scale(data):
    """Compare independent entered readings; never register a calibration."""
    if set(data) != {"reference", "check", "max_error_mm", "confirmed_readings"}:
        raise ValueError("Enter both measured spans and an explicit check discrepancy limit")
    if data["confirmed_readings"] is not True:
        raise ValueError("Confirm the independent readings match the selected physical spans")
    reference, check = _span(data["reference"]), _span(data["check"])
    if len(set(reference.endpoints + check.endpoints)) != 4:
        raise ValueError("Select four distinct source points for the two spans")
    factor, discrepancy = check_measured_mesh_scale(
        reference, check, max_error_mm=data["max_error_mm"],
    )
    return {
        "mm_per_source_unit": factor,
        "check_discrepancy_mm": discrepancy,
        "max_error_mm": data["max_error_mm"],
        "physically_validated": False,
    }, 200, {"Cache-Control": "no-store"}
