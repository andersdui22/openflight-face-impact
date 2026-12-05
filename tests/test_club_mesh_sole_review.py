"""Original source mesh, independent transform and correct separation from visual geometry."""

from dataclasses import replace

import numpy as np
import pytest
from test_club_mesh_landmark_registration import CHECK, FACTOR, FIT, ROTATION, SCALE, TRANSLATION

from openflight.camera.club_mesh_candidate import import_club_mesh_candidate
from openflight.camera.club_mesh_landmark_registration import (
    LandmarkReviewEvidence,
    register_club_mesh_landmarks,
)
from openflight.camera.club_mesh_sole_review import review_registered_mesh_sole
from openflight.camera.ground_impact import (
    GroundReference,
    SolePoseSample,
    analyze_ground_and_low_point,
)
from openflight.camera.rigid_frame import RigidFrameTransform

_PATCH = [
    (0, 0, 0), (12, 0, 1), (12, 0, 8), (0, 0, 9), (0, 0, 0), (12, 0, 8),
    (20, 15, 0), (21, 21, 2), (25, 16, 3),
]


@pytest.fixture
def model():
    landmark_points = [row.source_xyz for row in (*FIT, *CHECK)]
    payload = "\n".join(
        ["v " + " ".join(map(str, point)) for point in (*_PATCH, *landmark_points)]
        + ["f 1 2 3", "f 5 6 4", "f 7 8 9"]
    ).encode()
    mesh = import_club_mesh_candidate(payload, "obj")
    registration = register_club_mesh_landmarks(
        FIT, CHECK, mesh_sha256=mesh.source_sha256,
        scale=replace(SCALE, mesh_sha256=mesh.source_sha256),
        evidence=LandmarkReviewEvidence("club-local", "fit", "holdout", 0.1),
    )
    return mesh, registration


def test_keeps_all_unmodified_patch_vertices_in_the_same_measured_face_frame(model):
    mesh, registration = model
    report = review_registered_mesh_sole(
        mesh, registration, (1, 0), measurement_frame_id="club-local", sole_patch_confirmed=True
    )
    assert report.mesh_sha256 == mesh.source_sha256
    assert report.triangle_indexes == (0, 1)
    # Duplicate coordinates on the mesh's render seam are one geometric point.
    expected = FACTOR * np.asarray(_PATCH[:4]) @ ROTATION.T + TRANSLATION
    np.testing.assert_allclose(report.vertices_face_mm, expected)
    assert report.registration_max_check_mm < 1e-8
    assert not report.physically_validated


def test_the_registered_sole_can_supply_conditional_ground_and_low_point(model):
    sole = review_registered_mesh_sole(
        *model, (0, 1), measurement_frame_id="club-local", sole_patch_confirmed=True
    )
    reference = GroundReference(
        np.zeros(3), np.array([0, 0, 1]), np.array([1, 0, 0]), np.array([0, 0, 21]), 1.0,
    )
    samples = tuple(SolePoseSample(
        i, RigidFrameTransform(np.eye(3), np.array([x, 0, z]))
    ) for i, (x, z) in enumerate([(-19, -17), (-9, -27), (1, -32), (11, -12)]))
    result = analyze_ground_and_low_point(reference, np.asarray(sole.vertices_face_mm), samples)
    assert result.first_contact.ball_relative_mm == pytest.approx(-10)
    assert result.low_point.ball_relative_mm == pytest.approx(5)


@pytest.mark.parametrize(("indexes", "message"), (
    ((), "distinct original"), ((0, 0), "distinct original"), ((False,), "distinct original"),
    ((3,), "distinct original"), ((0, 2), "edge-connected"),
))
def test_requires_valid_connected_original_mesh_triangles(model, indexes, message):
    with pytest.raises(ValueError, match=message):
        review_registered_mesh_sole(
            *model, indexes, measurement_frame_id="club-local", sole_patch_confirmed=True
        )


def test_does_not_promote_visual_geometry_or_different_mesh_and_club_bindings(model):
    mesh, registration = model
    for registration_candidate, target, confirmed, message in (
        (registration, "club-local", False, "Confirm"),
        (None, "club-local", True, "exact source mesh"),
        (registration, "different-club-frame", True, "share the measured face frame"),
        (replace(registration, mesh_sha256="b" * 64), "club-local", True, "exact source mesh"),
    ):
        with pytest.raises(ValueError, match=message):
            review_registered_mesh_sole(
                mesh, registration_candidate, (0, 1), measurement_frame_id=target,
                sole_patch_confirmed=confirmed,
            )
