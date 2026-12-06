"""Combine independently reviewed inputs for an opt-in conditional ground replay."""

from dataclasses import dataclass
from hashlib import sha256

import numpy as np

from .club_mesh_sole_review import ClubMeshSoleReview
from .measured_club_sole_review import MeasuredSoleReview
from .recorded_ground_address_ball import GroundAddressBallReview
from .recorded_ground_marker_path import (
    GroundMarkerPathReport,
    GroundPathGeometry,
    review_recorded_ground_marker_path,
)


@dataclass(frozen=True)
class CalibratedGroundReplayInputs:
    """Explicit cross-source binding for the camera, physical club frame and sphere."""

    address: GroundAddressBallReview
    sole: ClubMeshSoleReview | MeasuredSoleReview
    club_profile: dict
    metric_setup: dict
    marker_measurement_frame_id: str
    expected_club_calibration_revision: str
    fixed_camera_and_club_geometry_confirmed: bool


@dataclass(frozen=True)
class CalibratedGroundReplay:
    """Bound independent reference provenance and conditional model output."""

    recording_id: str
    address_recording_id: str
    address_frame_sha256: tuple[str, ...]
    ground_board_recording_id: str
    ground_board_frame_sha256: str
    sole_mesh_sha256: str | None
    sole_measurement_evidence_ids: tuple[str, str] | None
    marker_measurement_frame_id: str
    result: GroundMarkerPathReport
    physically_validated: bool = False


def require_registered_sole_axes(sole, metric_setup):
    """Refuse a recorded scan whose explicit axis convention cannot match the pose."""
    if not isinstance(sole, ClubMeshSoleReview):
        return
    hand = metric_setup.get("face_handedness")
    sole_hand = sole.face_handedness
    if (sole_hand is not None and sole_hand != hand) or (hand == "right" and sole_hand != "right"):
        raise ValueError("Review the registered sole in the same measured handedness frame "
                         "as the club markers")


def _check_sources(manifest, bracket, inputs):
    if inputs.fixed_camera_and_club_geometry_confirmed is not True:
        raise ValueError("Confirm the fixed camera and shared physical club measurement frame")
    if (not isinstance(inputs.address, GroundAddressBallReview)
            or not isinstance(inputs.sole, (ClubMeshSoleReview, MeasuredSoleReview))):
        raise ValueError("Use the reviewed ground and address ball and calibrated sole")
    if inputs.marker_measurement_frame_id != inputs.sole.measurement_frame_id:
        raise ValueError("The reviewed sole and club markers do not share the measured face frame")
    require_registered_sole_axes(inputs.sole, inputs.metric_setup)
    optics = inputs.club_profile.get("calibration_json")
    if (not isinstance(optics, str)
            or sha256(optics.encode()).hexdigest() != inputs.address.optics_candidate_file_sha256):
        raise ValueError("Ground, address and tracked club must use the exact same camera optics")
    if inputs.metric_setup.get("ball_radius_mm") != inputs.address.measured_ball_radius_mm:
        raise ValueError("Address and club setup must use the same measured ball radius")
    if (not isinstance(bracket, (list, tuple)) or len(bracket) != 2 or not all(
        isinstance(value, int) and not isinstance(value, bool) for value in bracket
    )):
        raise ValueError("Choose the inclusive original frame window around the strike")
    before, after = bracket
    frames = {row["sha256"] for row in manifest["frames"] if before <= row["index"] <= after}
    if frames.intersection((*inputs.address.frame_sha256, inputs.address.board_frame_sha256)):
        raise ValueError("Board and stationary address frames cannot be reused as strike frames")
    if (manifest["id"] == inputs.address.recording_id
            and max(inputs.address.frame_indexes) >= before):
        raise ValueError("The stationary address window must end before the ground replay window")


def review_calibrated_ground_replay(stream, manifest, bracket, *, inputs, annotations):
    """Run the already qualified marker model against reviewed references, without saving."""
    _check_sources(manifest, bracket, inputs)
    geometry = GroundPathGeometry(
        inputs.club_profile, inputs.metric_setup, inputs.address.reference,
        np.asarray(inputs.sole.vertices_face_mm), inputs.expected_club_calibration_revision,
    )
    result = review_recorded_ground_marker_path(
        stream, manifest, bracket, geometry=geometry, annotations=annotations
    )
    address, sole = inputs.address, inputs.sole
    scan = isinstance(sole, ClubMeshSoleReview)
    mesh_hash = sole.mesh_sha256 if scan else None
    measured_ids = None if scan else (sole.primary_evidence_id, sole.repeat_evidence_id)
    return CalibratedGroundReplay(
        manifest["id"], address.recording_id, address.frame_sha256, address.board_recording_id,
        address.board_frame_sha256, mesh_hash, measured_ids, inputs.marker_measurement_frame_id,
        result,
    )
