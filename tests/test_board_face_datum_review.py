"""Board-to-face mapping requires independent metric and surface evidence."""

from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest
import test_real_shot_marker_geometry_sidecar as fixture

from openflight.camera.board_face_datum_review import BoardFaceEvidence, review_board_face_datum
from openflight.camera.club_mesh_face_geometry import MeasuredMeshSpan, MeshFaceAxes

_BINDING = {"player_id": "player-1", "club_id": "my-7i"}


def _evidence(sidecar, hand, curved):
    angle = np.deg2rad(28)
    rotation = np.array([[1, 0, 0], [0, np.cos(angle), -np.sin(angle)], [0, np.sin(angle), np.cos(angle)]])
    centre = np.array([43.0, 29.0, 12.0])

    def xyz(point):
        return tuple(centre + rotation @ point)

    def surface(xy):
        return tuple(xyz((x, y,
                          np.sqrt(250**2 - x*x) - 250 + np.sqrt(180**2 - y*y) - 180 if curved else 0))
                     for x, y in xy)

    axes = MeshFaceAxes(tuple(centre), xyz((-30 if hand == "right" else 30, 0, 0)),
                       xyz((0, 15, 0)), xyz((0, 0, 15)), hand)
    return BoardFaceEvidence(
        sidecar["recording_id"], "fit", "held-out", "scale", axes,
        surface([(x, y) for x in (-30, -10, 10, 30) for y in (-10, 10)]),
        surface([(-18, -13), (18, 12), (-24, 14), (26, -13)]),
        surface([(-39, -19), (39, -19), (39, 19), (-39, 19)]),
        MeasuredMeshSpan(((5, 5, 0), (35, 5, 0)), 30.0),
        "curved" if curved else "planar", 0.1,
    ), rotation, centre


@pytest.mark.parametrize(("hand", "count"), [("left", 4), ("right", 5)])
def test_metric_face_frame_does_not_inherit_board_plane(hand, count):
    profile, candidate, labels = fixture._fixtures(count)
    sidecar = fixture._bind(profile, candidate, labels[::-1])
    before = deepcopy(sidecar), deepcopy(profile)
    evidence, board_rotation, centre = _evidence(sidecar, hand, count == 5)
    result = review_board_face_datum(sidecar, profile, evidence, **_BINDING)
    assert np.linalg.det(result["proper_board_to_face_rotation"]) == pytest.approx(1.0)
    assert result["centre_xyz_board_mm"] == pytest.approx(centre)
    for expected, observed in zip(sidecar["markers_by_reference_index"],
                                  result["anatomical_marker_positions"], strict=True):
        local = (np.array(expected["xyz_board_mm"]) - centre) @ board_rotation
        if hand == "right":
            local[0] *= -1
        assert observed["marker_id"] == expected["marker_id"]
        assert observed["xyz_face_mm"] == pytest.approx(local)
    assert result["outline_review"]["heel_to_toe_chord_mm"] == pytest.approx(78)
    if count == 5:
        assert result["bulge_radius_mm"] == pytest.approx(250)
        assert result["roll_radius_mm"] == pytest.approx(180)
    else:
        assert result["bulge_radius_mm"] is None
    assert not result["metric_impact_ready"] and not result["physically_validated"]
    assert (sidecar, profile) == before


def test_rejects_stale_club_same_check_evidence_bad_scale_and_wrong_axes():
    profile, candidate, labels = fixture._fixtures(4)
    sidecar = fixture._bind(profile, candidate, labels)
    evidence, *_ = _evidence(sidecar, "left", False)
    checks = [
        (replace(evidence, recording_id="different"), "same rigid"),
        (replace(evidence, check_evidence_id="fit"), "separate"),
        (replace(evidence, held_out=evidence.fit[:4]), "Check points"),
        (replace(evidence, physical_scale_check=replace(evidence.physical_scale_check, measured_mm=29)), "disagrees"),
        (replace(evidence, axes=replace(evidence.axes, face_handedness="right")), "outward"),
    ]
    for bad, why in checks:
        with pytest.raises(ValueError, match=why):
            review_board_face_datum(sidecar, profile, bad, **_BINDING)
    with pytest.raises(ValueError, match="stale"):
        review_board_face_datum(sidecar, profile, evidence, **{**_BINDING, "club_id": "different"})


@pytest.mark.parametrize("hand", ["left", "right"])
def test_observed_curved_face_edges_do_not_tilt_the_recovered_tangent(hand):
    profile, candidate, labels = fixture._fixtures(5)
    sidecar = fixture._bind(profile, candidate, labels)
    evidence, world_rotation, origin = _evidence(sidecar, hand, True)

    def point_on_face(x, y):
        z = np.sqrt(250**2 - x*x) - 250 + np.sqrt(180**2 - y*y) - 180
        return tuple(origin + world_rotation @ np.array([x, y, z]))

    evidence = replace(evidence, axes=replace(
        evidence.axes,
        toe_xyz=point_on_face(-34 if hand == "right" else 34, 0),
        crown_xyz=point_on_face(0, 17),
    ))
    result = review_board_face_datum(sidecar, profile, evidence, **_BINDING)
    assert np.asarray(result["proper_board_to_face_rotation"]) == pytest.approx(world_rotation.T, abs=1e-6)
    assert result["bulge_radius_mm"] == pytest.approx(250)
    assert result["roll_radius_mm"] == pytest.approx(180)
    assert result["held_out_max_error_mm"] < 1e-7
    assert not result["metric_impact_ready"]


def test_curved_tangent_is_frozen_before_independent_checks():
    profile, candidate, labels = fixture._fixtures(5)
    sidecar = fixture._bind(profile, candidate, labels)
    evidence, world_rotation, _ = _evidence(sidecar, "right", True)
    baseline = review_board_face_datum(sidecar, profile, evidence, **_BINDING)

    def shift(mm):
        point = tuple(np.asarray(evidence.held_out[0]) + world_rotation[:, 2] * mm)
        return replace(evidence, held_out=(point, *evidence.held_out[1:]))

    different_check = review_board_face_datum(sidecar, profile, shift(.05), **_BINDING)
    assert different_check["proper_board_to_face_rotation"] == baseline["proper_board_to_face_rotation"]
    assert different_check["bulge_radius_mm"] == baseline["bulge_radius_mm"]
    assert different_check["roll_radius_mm"] == baseline["roll_radius_mm"]
    assert different_check["held_out_max_error_mm"] == pytest.approx(.05)
    with pytest.raises(ValueError, match="independent board-frame"):
        review_board_face_datum(sidecar, profile, shift(.2), **_BINDING)
