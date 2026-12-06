"""Actual calibrated pose solve on synthetic images with an independently defined plane."""

from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import cv2 as cv
import numpy as np
import pytest
from test_real_shot_live_metric_profile import _setup
from test_real_shot_pose_3d import ROTATION

from openflight.camera.ground_impact import GroundReference
from openflight.camera.ground_replay_evidence import GroundFrameOrigin
from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile
from openflight.camera.recorded_ground_marker_path import (
    BoundGroundMarker,
    GroundMarkerFrame,
    GroundPathGeometry,
    review_recorded_ground_marker_path,
)

# pylint: disable=no-member


def _scene(curved, hide_fifth, lateral_mm=0):
    manifest, club, setup = _setup(curved)
    profile = prepare_live_metric_profile(manifest, club, setup)
    camera = profile.calibration
    width, height = camera.image_size
    sole = np.array([[0, -2, 0], [0, 2, 0], [3, 0, 3]])
    rotated = sole @ ROTATION.T
    deepest = rotated[rotated[:, 2].argmax()]
    plane = np.array([0, 0, 430])
    reference = GroundReference(plane, np.array([0, 0, -1]), np.array([1, 0, 0]),
                                np.array([0, 0, 409]), 1.0)
    geometry = GroundPathGeometry(club, setup, reference, sole)
    rig = cv.Rodrigues(ROTATION)[0]
    manifest.update(state="complete", frames=[])
    stream = BytesIO()
    annotations = []
    for index, (x, clearance) in enumerate([(-15, 5), (-5, -5), (5, -10), (15, 10)]):
        translation = np.array([x - deepest[0], lateral_mm, plane[2] - clearance - deepest[2]])
        image_points = cv.projectPoints(
            np.asarray(profile.marker_xyz_mm, dtype=float), rig, translation,
            camera.camera_matrix, camera.distortion,
        )[0].reshape(-1, 2)
        raster = np.full((height, width), 28 + index, dtype=np.uint8)
        markers = []
        for j, (name, px) in enumerate(zip(profile.marker_ids, image_points, strict=True)):
            if curved and hide_fifth and index == 1 and j == 4:
                markers.append(BoundGroundMarker(name, (-60, 900), "estimated"))
                continue
            markers.append(BoundGroundMarker(name, tuple(px), "observed"))
            cv.circle(raster, tuple(np.rint(px).astype(int)), 2, 240, -1)
        luma = raster.tobytes()
        payload = luma + bytes([128]) * (len(luma) // 2)
        raw_digest, luma_digest = sha256(payload).hexdigest(), sha256(luma).hexdigest()
        sequence = 200 + index
        origin = GroundFrameOrigin(manifest["id"], index, sequence, raw_digest, luma_digest, None)
        annotations.append(GroundMarkerFrame(origin, tuple(markers)))
        manifest["frames"].append({
            "index": index, "offset": stream.tell(), "size": len(payload), "sha256": raw_digest,
            "driver_sample": {"delivery_sequence": sequence, "discontinuity": False},
        })
        stream.write(payload)
    return stream, manifest, geometry, annotations


@pytest.mark.parametrize(("curved", "hide_fifth"), ((False, False), (True, False), (True, True)))
def test_verified_image_markers_reconstruct_supported_models_with_optional_fifth(curved, hide_fifth):
    lateral = -15 if curved and not hide_fifth else 0
    stream, manifest, geometry, annotations = _scene(curved, hide_fifth, lateral)
    report = review_recorded_ground_marker_path(
        stream, manifest, (0, 3), geometry=geometry, annotations=annotations
    )
    assert not report.physically_validated and not report.sensor_timing_verified
    assert {row.status for row in report.pose_frames} == {"supported_model_pose"}
    counts = [row.strong_observation_count for row in report.pose_frames]
    assert counts == ([5, 4 if hide_fifth else 5, 5, 5] if curved else [4] * 4)
    assert max(row.reprojection_rms_px for row in report.pose_frames) < 1e-5
    assert report.analysis.first_contact.status == "estimated"
    assert report.analysis.first_contact.ball_relative_mm == pytest.approx(-10, abs=1e-4)
    assert report.analysis.low_point.status == "sampled"
    assert report.analysis.low_point.ball_relative_mm == pytest.approx(5, abs=1e-4)


@pytest.mark.parametrize(("mutation", "status", "reason"), (
    ("weak", "less_than_four_strong_observations", "missing_or_unqualified_replay_pose"),
    ("duplicate_identity", "invalid_marker_evidence", "missing_or_unqualified_replay_pose"),
    ("bad_pixel", "pose_not_supported", "missing_or_unqualified_replay_pose"),
    ("wrong_origin", "origin_mismatch", "pose_original_frame_mismatch"),
))
def test_no_pose_bridge_across_weak_duplicate_invalid_or_unrelated_evidence(mutation, status, reason):
    stream, manifest, geometry, annotations = _scene(False, False)
    row = annotations[1]
    first, second, *rest = row.markers
    if mutation == "weak":
        annotations[1] = replace(row, markers=(replace(first, evidence="weak_observed"), second, *rest))
    elif mutation == "duplicate_identity":
        annotations[1] = replace(row, markers=(replace(first, identity=second.identity), second, *rest))
    elif mutation == "bad_pixel":
        annotations[1] = replace(row, markers=(replace(first, xy_px=(-1, 3)), second, *rest))
    else:
        annotations[1] = replace(row, origin=replace(row.origin, payload_sha256="b" * 64))
    result = review_recorded_ground_marker_path(
        stream, manifest, (0, 3), geometry=geometry, annotations=annotations
    )
    assert result.pose_frames[1].status == status
    assert result.analysis.first_contact.reason == result.analysis.low_point.reason == reason
    assert result.analysis.first_contact.ball_relative_mm is None
    assert result.analysis.low_point.ball_relative_mm is None


def test_does_not_drop_a_strong_fifth_marker_to_resolve_an_ambiguous_full_fit():
    stream, manifest, geometry, annotations = _scene(True, False)
    report = review_recorded_ground_marker_path(
        stream, manifest, (0, 3), geometry=geometry, annotations=annotations
    )
    assert report.pose_frames[1].status == "pose_not_supported"
    assert report.pose_frames[1].strong_observation_count == 5
    assert report.analysis.first_contact.reason == "missing_or_unqualified_replay_pose"
    assert report.analysis.low_point.reason == "missing_or_unqualified_replay_pose"


@pytest.mark.parametrize("curved", (False, True))
def test_right_handed_ground_replay_uses_same_face_axes_for_marker_pose_and_asymmetric_sole(curved):
    from test_real_shot_live_metric_profile import _handed_setup

    stream, manifest, geometry, annotations = _scene(curved, True)
    baseline = review_recorded_ground_marker_path(
        stream, manifest, (0, 3), geometry=geometry, annotations=annotations
    )
    _, right_club, right_setup = _handed_setup(curved, "right")
    # Same independently drawn scene. Express the physical sole in the
    # right club's toe-positive face frame, just like its physical dots.
    right = replace(geometry, club_profile=right_club, metric_setup=right_setup,
                    sole_xyz_face_mm=geometry.sole_xyz_face_mm * [-1, 1, 1])
    compared = review_recorded_ground_marker_path(
        stream, manifest, (0, 3), geometry=right, annotations=annotations
    )
    assert all(row.status == "supported_model_pose" for row in compared.pose_frames)
    assert compared.analysis.first_contact.status == "estimated"
    assert compared.analysis.first_contact.ball_relative_mm == pytest.approx(
        baseline.analysis.first_contact.ball_relative_mm, abs=1e-4
    )
    assert compared.analysis.low_point.ball_relative_mm == pytest.approx(
        baseline.analysis.low_point.ball_relative_mm, abs=1e-4
    )
    assert [row.clearance_mm for row in compared.analysis.clearance_samples] == pytest.approx(
        [row.clearance_mm for row in baseline.analysis.clearance_samples], abs=1e-4
    )
