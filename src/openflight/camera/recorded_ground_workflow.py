"""Decode explicit input for a non-saving offline ground review."""

from dataclasses import asdict

from .ground_replay_evidence import GroundFrameOrigin
from .measured_club_sole_review import (
    MeasuredSolePoint,
    MeasuredSoleProtocol,
    review_measured_club_sole,
)
from .recorded_calibrated_ground_replay import (
    CalibratedGroundReplayInputs,
    review_calibrated_ground_replay,
)
from .recorded_ground_address_ball import (
    GroundBallReviewInputs,
    review_recorded_ground_address_ball,
)
from .recorded_ground_board_plane import review_recorded_ground_board_plane
from .recorded_ground_marker_path import BoundGroundMarker, GroundMarkerFrame

GROUND_REPLAY_SCHEMA = "openflight-ground-replay-review-v1"


def _object(data, keys, message):
    if not isinstance(data, dict) or set(data) != keys:
        raise ValueError(message)
    return data


def _sole_points(data):
    if not isinstance(data, list) or not 3 <= len(data) <= 64:
        raise ValueError("Supply 3–64 original measured sole points")
    return tuple(
        MeasuredSolePoint(**_object(row, {"point_id", "xyz_face_mm"}, "Use named sole points"))
        for row in data
    )


def parse_recorded_measured_sole(data):
    """Reuse the repeat-measurement review; do not accept a pre-approved numeric sole."""
    body = _object(data, {"primary", "independent_repeat", "protocol"},
                   "Supply the original measured points and their independent repeat")
    protocol = _object(body["protocol"], {
        "measurement_frame_id", "primary_evidence_id", "repeat_evidence_id",
        "max_point_disagreement_mm", "contact_region_confirmed",
    }, "Supply physical sole measurement provenance")
    return review_measured_club_sole(
        _sole_points(body["primary"]), _sole_points(body["independent_repeat"]),
        protocol=MeasuredSoleProtocol(**protocol),
    )


def parse_recorded_ground_marker_annotations(data):
    """Convert explicit per-frame observations, preserving their original hashes."""
    if not isinstance(data, list) or not 2 <= len(data) <= 32:
        raise ValueError("Supply two to 32 ordered original annotation frames")
    rows = []
    for row in data:
        _object(row, {"origin", "markers"}, "Supply an original frame identity and markers")
        origin = _object(row["origin"], {
            "recording_id", "frame_index", "delivery_sequence", "payload_sha256",
            "luminance_sha256", "duplicate_of_index",
        }, "Supply original frame, delivery and hash provenance")
        markers = row["markers"]
        if not isinstance(markers, list) or len(markers) > 5:
            raise ValueError("Supply explicitly observed, weak or estimated named image points")
        rows.append(GroundMarkerFrame(
            GroundFrameOrigin(**origin),
            tuple(BoundGroundMarker(**_object(
                item, {"identity", "xy_px", "evidence"}, "Label the original marker observation",
            )) for item in markers),
        ))
    return tuple(rows)


def ground_replay_source_ids(data):
    """Validate request roles before selecting any recording."""
    body = _object(data, {
        "id", "board", "address", "strike_window", "club_profile", "metric_setup", "sole",
        "marker_measurement_frame_id", "expected_club_calibration_revision",
        "fixed_camera_and_club_geometry_confirmed", "annotations",
    }, "Supply separate ground board, address ball, sole and original strike evidence")
    board = _object(body["board"], {
        "id", "index", "frame_sha256", "orientation_choice",
        "board_surface_offset_mm", "surface_and_target_confirmed",
    }, "Identify the original ground board and confirmed orientation")
    address = _object(body["address"], {
        "id", "frame_indexes", "frame_sha256", "center_hint_xy_px",
        "stationary_radius_hint_px", "measured_ball_radius_mm",
        "max_center_disagreement_mm", "max_plane_penetration_mm", "near_ball_mm",
        "stationary_ball_confirmed", "unchanged_fixed_camera_confirmed",
    }, "Supply the original address frames and observed stationary ball evidence")
    return board["id"], address["id"], body["id"]


def review_ground_recordings(data, *, board_source, address_source, strike_source):
    """Rebuild the ground reference from original bytes; do not save session results."""
    board_stream, board_manifest = board_source
    address_stream, address_manifest = address_source
    strike_stream, strike_manifest = strike_source
    if tuple(item["id"] for item in (board_manifest, address_manifest, strike_manifest)) != (
        ground_replay_source_ids(data)
    ):
        raise ValueError("Selected recording IDs do not match the reviewed originals")
    club = data["club_profile"]
    if not isinstance(club, dict) or not isinstance(data["metric_setup"], dict):
        raise ValueError("Use the reviewed club and measured setup")
    raw_optics = club.get("calibration_json")
    board = review_recorded_ground_board_plane(
        board_stream, board_manifest, {**data["board"], "optics_candidate_json": raw_optics}
    )
    address = {key: value for key, value in data["address"].items() if key != "id"}
    for key in ("frame_indexes", "frame_sha256", "center_hint_xy_px"):
        if not isinstance(address[key], list):
            raise ValueError("Supply the original address frame lists and search region")
        address[key] = tuple(address[key])
    ball = review_recorded_ground_address_ball(
        address_stream, address_manifest, board,
        GroundBallReviewInputs(optics_candidate_json=raw_optics, **address),
    )
    inputs = CalibratedGroundReplayInputs(
        ball, parse_recorded_measured_sole(data["sole"]), club, data["metric_setup"],
        data["marker_measurement_frame_id"], data["expected_club_calibration_revision"],
        data["fixed_camera_and_club_geometry_confirmed"],
    )
    result = review_calibrated_ground_replay(
        strike_stream, strike_manifest, data["strike_window"], inputs=inputs,
        annotations=parse_recorded_ground_marker_annotations(data["annotations"]),
    )
    return {**asdict(result), "schema": GROUND_REPLAY_SCHEMA, "archived": False}
