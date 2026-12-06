"""Decode explicit input for a non-saving offline ground review."""

from dataclasses import asdict
from math import isfinite

from .club_mesh_sole_review import review_original_studio_sole
from .ground_replay_evidence import GroundFrameOrigin
from .mat_supported_ball_review import compare_mat_supported_ball
from .measured_club_sole_review import (
    MeasuredSolePoint,
    MeasuredSoleProtocol,
    review_measured_club_sole,
)
from .real_shot_live_metric_profile import prepare_live_metric_profile
from .recorded_calibrated_ground_replay import (
    CalibratedGroundReplayInputs,
    require_registered_sole_axes,
    review_calibrated_ground_replay,
)
from .recorded_ground_address_ball import (
    GroundBallReviewInputs,
    review_recorded_ground_address_ball,
)
from .recorded_ground_board_plane import review_recorded_ground_board_plane
from .recorded_ground_marker_path import BoundGroundMarker, GroundMarkerFrame
from .recorded_ground_window import read_ground_original_window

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


def review_ground_measured_sole_summary(data):
    """Review measured points in the existing model without producing a ground result."""
    reviewed = parse_recorded_measured_sole(data)
    return {
        "schema": "openflight-ground-measured-sole-review-v1",
        "measurement_frame_id": reviewed.measurement_frame_id,
        "primary_evidence_id": reviewed.primary_evidence_id,
        "repeat_evidence_id": reviewed.repeat_evidence_id,
        "point_ids": reviewed.point_ids,
        "repeat_rms_mm": reviewed.repeat_rms_mm,
        "repeat_max_mm": reviewed.repeat_max_mm,
        "physically_validated": False,
        "archived": False,
    }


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
    return (*_board_and_address_ids(body), body["id"])


def _board_and_address_ids(body):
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
    return board["id"], address["id"]


def _mat_support_packet(data):
    packet = _object(
        data, {"resting_on_reviewed_mat", "max_disagreement_mm"},
        "Supply the confirmed mat support and its comparison limit",
    )
    limit = packet["max_disagreement_mm"]
    if (
        packet["resting_on_reviewed_mat"] is not True
        or not isinstance(limit, (int, float))
        or isinstance(limit, bool)
        or not isfinite(limit) or limit <= 0
    ):
        raise ValueError("Confirm the ball rested on the reviewed mat and provide a positive limit")
    return limit


def ground_address_source_ids(data):
    """Require original recording roles and exact, explicit address input."""
    keys = {"board", "address", "optics_candidate_json"}
    if isinstance(data, dict) and "mat_support_check" in data:
        _mat_support_packet(data["mat_support_check"])
        keys.add("mat_support_check")
    body = _object(data, keys, "Supply the original board, address ball and shared optics")
    return _board_and_address_ids(body)


def _mat_support_summary(ball, packet):
    limit = _mat_support_packet(packet)
    try:
        compared = compare_mat_supported_ball(
            ball, resting_on_reviewed_mat=True, max_disagreement_mm=limit,
        )
    except ValueError as error:
        return {"status": "withheld", "reason": str(error), "physically_validated": False}
    return {
        **asdict(compared), "status": "consistent_within_limit", "max_disagreement_mm": limit,
    }


def _review_board_and_address(data, optics, board_source, address_source):
    board_stream, board_manifest = board_source
    address_stream, address_manifest = address_source
    if (board_manifest["id"], address_manifest["id"]) != _board_and_address_ids(data):
        raise ValueError("Selected board and address IDs do not match the reviewed originals")
    board = review_recorded_ground_board_plane(
        board_stream, board_manifest, {**data["board"], "optics_candidate_json": optics}
    )
    address = {key: value for key, value in data["address"].items() if key != "id"}
    for key in ("frame_indexes", "frame_sha256", "center_hint_xy_px"):
        if not isinstance(address[key], list):
            raise ValueError("Supply the original address frame lists and search region")
        address[key] = tuple(address[key])
    return review_recorded_ground_address_ball(
        address_stream, address_manifest, board,
        GroundBallReviewInputs(optics_candidate_json=optics, **address),
    )


def review_ground_stationary_address(data, *, board_source, address_source):
    """Report source-backed optical agreement, without persisting or publishing a ground model."""
    ground_address_source_ids(data)
    ball = _review_board_and_address(data, data["optics_candidate_json"], board_source, address_source)
    result = {
        "schema": "openflight-ground-stationary-address-review-v1",
        "recording_id": ball.recording_id,
        "frame_indexes": ball.frame_indexes,
        "frame_sha256": ball.frame_sha256,
        "board_recording_id": ball.board_recording_id,
        "board_frame_sha256": ball.board_frame_sha256,
        "center_disagreement_mm": ball.center_disagreement_mm,
        "max_angular_residual_rad": ball.max_angular_residual_rad,
        "archived": False,
        "physically_validated": False,
    }
    if "mat_support_check" in data:
        result["mat_support_review"] = _mat_support_summary(ball, data["mat_support_check"])
    return result


def prepare_ground_strike_inputs(stream, manifest, data):
    """Provide original frame receipts and the exact saved calibration to mark against."""
    body = _object(
        data, {"id", "strike_window", "club_profile", "metric_setup"},
        "Select an original strike window and the calibrated club",
    )
    bracket = body["strike_window"]
    if body["id"] != manifest["id"] or not isinstance(bracket, list) or len(bracket) != 2:
        raise ValueError("Select the inclusive window in the open strike recording")
    profile = prepare_live_metric_profile(manifest, body["club_profile"], body["metric_setup"])
    origins = read_ground_original_window(stream, manifest, *bracket)
    return {
        "schema": "openflight-ground-strike-inputs-v1",
        "recording_id": manifest["id"],
        "calibration_revision": profile.revision,
        "marker_ids": profile.marker_ids,
        "origins": [asdict(origin) for origin in origins],
        "archived": False,
        "physically_validated": False,
        "sensor_timing_verified": False,
    }


def review_ground_recordings(data, *, board_source, address_source, strike_source, sole_mesh_source=None):
    """Rebuild the ground reference from original bytes; do not save session results."""
    strike_stream, strike_manifest = strike_source
    if strike_manifest["id"] != ground_replay_source_ids(data)[2]:
        raise ValueError("Selected strike recording ID does not match the reviewed original")
    club = data["club_profile"]
    if not isinstance(club, dict) or not isinstance(data["metric_setup"], dict):
        raise ValueError("Use the reviewed club and measured setup")
    sole = (review_original_studio_sole(*sole_mesh_source, data["sole"])
            if sole_mesh_source else parse_recorded_measured_sole(data["sole"]))
    require_registered_sole_axes(sole, data["metric_setup"])
    ball = _review_board_and_address(data, club.get("calibration_json"), board_source, address_source)
    inputs = CalibratedGroundReplayInputs(
        ball, sole, club, data["metric_setup"],
        data["marker_measurement_frame_id"], data["expected_club_calibration_revision"],
        data["fixed_camera_and_club_geometry_confirmed"],
    )
    result = review_calibrated_ground_replay(
        strike_stream, strike_manifest, data["strike_window"], inputs=inputs,
        annotations=parse_recorded_ground_marker_annotations(data["annotations"]),
    )
    return {**asdict(result), "schema": GROUND_REPLAY_SCHEMA, "archived": False}
