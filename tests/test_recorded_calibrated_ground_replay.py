"""Coherent synthetic original board/ball/club/sole provenance for the ground branch."""

from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import cv2 as cv
import numpy as np
import pytest
from test_club_mesh_landmark_registration import CHECK, FIT
from test_recorded_ground_marker_path import _scene

from openflight.camera.club_mesh_candidate import import_club_mesh_candidate
from openflight.camera.club_mesh_face_geometry import MeasuredMeshSpan
from openflight.camera.club_mesh_landmark_registration import (
    LandmarkReviewEvidence,
    ReviewedMeshScale,
    register_club_mesh_landmarks,
)
from openflight.camera.club_mesh_sole_review import review_registered_mesh_sole
from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile
from openflight.camera.recorded_calibrated_ground_replay import (
    CalibratedGroundReplayInputs,
    review_calibrated_ground_replay,
)
from openflight.camera.recorded_ground_address_ball import (
    GroundBallReviewInputs,
    review_recorded_ground_address_ball,
)
from openflight.camera.recorded_ground_board_plane import GroundBoardPlaneReview

# pylint: disable=no-member


def _sole(initial):
    xyz = (*initial, *(row.source_xyz for row in (*FIT, *CHECK)))
    raw = "\n".join(["v " + " ".join(map(str, point)) for point in xyz] + ["f 1 2 3"]).encode()
    mesh = import_club_mesh_candidate(raw, "obj")
    scale = ReviewedMeshScale(
        mesh.source_sha256, "generated scale",
        MeasuredMeshSpan(((30.0, 0.0, 0.0), (50.0, 0.0, 0.0)), 20.0),
        MeasuredMeshSpan(((50.0, 0.0, 15.0), (50.0, 12.0, 15.0)), 12.0), .1,
    )
    fit = tuple(replace(row, face_xyz_mm=row.source_xyz) for row in FIT)
    check = tuple(replace(row, face_xyz_mm=row.source_xyz) for row in CHECK)
    registration = register_club_mesh_landmarks(
        fit, check, mesh_sha256=mesh.source_sha256, scale=scale,
        evidence=LandmarkReviewEvidence("virtual club frame", "fit", "held-out", .1),
    )
    return review_registered_mesh_sole(
        mesh, registration, (0,), measurement_frame_id="virtual club frame",
        sole_patch_confirmed=True,
    )


def _address(manifest, geometry, profile):
    optics = geometry.club_profile["calibration_json"]
    ref = geometry.reference
    board = GroundBoardPlaneReview(
        "virtual board", 3, "a" * 64, sha256(optics.encode()).hexdigest(), 0,
        tuple(ref.plane_origin_mm), tuple(ref.outward_normal), tuple(ref.target_forward),
        .1, .2, .3, 4,
    )
    mode = manifest["mode"]
    shape = mode["height"], mode["width"]
    matrix = profile.calibration.camera_matrix
    x, y = round(matrix[0, 2]), round(matrix[1, 2])
    stream = BytesIO()
    entries = []
    for index, value in enumerate((155, 159, 163)):
        raster = np.full(shape, 28, np.uint8)
        cv.circle(raster, (x, y), 35, value, -1)
        payload = raster.tobytes() + bytes([128]) * (raster.size // 2)
        entries.append({"index": index, "sha256": sha256(payload).hexdigest(),
                        "offset": stream.tell(), "size": len(payload)})
        stream.write(payload)
    recording = {**manifest, "id": "virtual address", "frames": entries}
    inputs = GroundBallReviewInputs(
        optics, (0, 1, 2), tuple(row["sha256"] for row in entries), (x, y), 35,
        profile.ball_radius_mm, 2, 2, 1, True, True,
    )
    return review_recorded_ground_address_ball(stream, recording, board, inputs)


@pytest.fixture
def reviewed():
    stream, manifest, geometry, annotations = _scene(False, False)
    profile = prepare_live_metric_profile(manifest, geometry.club_profile, geometry.metric_setup)
    ground = _address(manifest, geometry, profile)
    sole = _sole(geometry.sole_xyz_face_mm)
    inputs = CalibratedGroundReplayInputs(
        ground, sole, geometry.club_profile, geometry.metric_setup, "virtual club frame",
        profile.revision, True,
    )
    return stream, manifest, inputs, annotations


def test_replay_links_optical_address_and_registered_sole_for_separate_conditional_results(reviewed):
    stream, manifest, inputs, annotations = reviewed
    result = review_calibrated_ground_replay(
        stream, manifest, (0, 3), inputs=inputs, annotations=annotations
    )
    assert result.address_frame_sha256 == inputs.address.frame_sha256
    assert result.ground_board_frame_sha256 == "a" * 64
    assert result.sole_mesh_sha256 == inputs.sole.mesh_sha256
    assert result.marker_measurement_frame_id == inputs.sole.measurement_frame_id
    assert result.result.analysis.first_contact.ball_relative_mm == pytest.approx(-10, abs=1.5)
    assert result.result.analysis.low_point.ball_relative_mm == pytest.approx(5, abs=1.5)
    assert not result.physically_validated and not result.result.sensor_timing_verified


@pytest.mark.parametrize(("mutation", "message"), (
    ("moving_camera", "fixed camera"),
    ("wrong_sole", "share the measured face frame"),
    ("other_optics", "exact same camera optics"),
    ("other_ball", "same measured ball radius"),
    ("reused_frame", "cannot be reused"),
    ("future_address", "end before the ground replay"),
    ("stale_club", "club calibration changed"),
))
def test_good_standalone_inputs_do_not_override_incompatible_replay_sources(reviewed, mutation, message):
    stream, manifest, data, annotations = reviewed
    if mutation == "moving_camera":
        data = replace(data, fixed_camera_and_club_geometry_confirmed=False)
    elif mutation == "wrong_sole":
        data = replace(data, marker_measurement_frame_id="other club")
    elif mutation == "other_optics":
        data = replace(data, club_profile={**data.club_profile, "calibration_json": "{}"})
    elif mutation == "other_ball":
        data = replace(data, metric_setup={**data.metric_setup, "ball_radius_mm": 44.})
    elif mutation == "reused_frame":
        data = replace(data, address=replace(data.address, board_frame_sha256=manifest["frames"][1]["sha256"]))
    elif mutation == "future_address":
        data = replace(data, address=replace(data.address, recording_id=manifest["id"]))
    else:
        data = replace(data, expected_club_calibration_revision="stale")
    with pytest.raises(ValueError, match=message):
        review_calibrated_ground_replay(
            stream, manifest, (0, 3), inputs=data, annotations=annotations
        )


def test_replay_can_use_independently_reviewed_sole_without_a_scan(reviewed):
    from openflight.camera.measured_club_sole_review import (
        MeasuredSolePoint,
        MeasuredSoleProtocol,
        review_measured_club_sole,
    )

    stream, manifest, inputs, annotations = reviewed
    measured = tuple(
        MeasuredSolePoint(str(i), coordinates) for i, coordinates in enumerate(inputs.sole.vertices_face_mm)
    )
    repeat = (*measured[:2], replace(measured[2], xyz_face_mm=(3.02, 0, 3)))
    sole = review_measured_club_sole(
        measured, repeat,
        protocol=MeasuredSoleProtocol(inputs.marker_measurement_frame_id, "one", "two", .05, True),
    )
    result = review_calibrated_ground_replay(
        stream, manifest, (0, 3), inputs=replace(inputs, sole=sole), annotations=annotations
    )
    assert result.sole_mesh_sha256 is None
    assert result.sole_measurement_evidence_ids == ("one", "two")
    assert result.result.analysis.first_contact.ball_relative_mm == pytest.approx(-10, abs=1.5)
    assert result.result.analysis.low_point.ball_relative_mm == pytest.approx(5, abs=1.5)


def test_registered_sole_and_marker_axes_cannot_use_different_handedness_conventions(reviewed):
    stream, manifest, inputs, annotations = reviewed
    mismatched = replace(inputs, sole=replace(inputs.sole, face_handedness="right"))
    with pytest.raises(ValueError, match="same measured handedness frame"):
        review_calibrated_ground_replay(stream, manifest, (0, 3), inputs=mismatched,
                                       annotations=annotations)
