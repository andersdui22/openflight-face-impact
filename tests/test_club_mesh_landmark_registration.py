"""Known synthetic mesh-to-measured-frame registration and fail-closed cases."""

from dataclasses import asdict, replace

import numpy as np
import pytest

from openflight.camera.club_mesh_face_geometry import MeasuredMeshSpan
from openflight.camera.club_mesh_landmark_registration import (
    LandmarkReviewEvidence,
    MeshLandmarkPair,
    ReviewedMeshScale,
    register_club_mesh_landmarks,
)

SOURCE_HASH = "b" * 64
ROTATION = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
TRANSLATION = np.array([4.0, -13.0, 22.0])
FACTOR = 2.5
SCALE = ReviewedMeshScale(
    SOURCE_HASH,
    "caliper-scale",
    MeasuredMeshSpan(((30.0, 0.0, 0.0), (50.0, 0.0, 0.0)), 50.0),
    MeasuredMeshSpan(((50.0, 0.0, 15.0), (50.0, 12.0, 15.0)), 30.0),
    0.1,
)


def _pairs(source, prefix, rotation=ROTATION):
    return tuple(
        MeshLandmarkPair(prefix + str(index), point, tuple(FACTOR * rotation @ point + TRANSLATION))
        for index, point in enumerate(source)
    )


FIT = _pairs(((0, 0, 0), (8, 0, 0), (0, 12, 0), (0, 0, 6), (7, 9, 3)), "fit-")
CHECK = _pairs(((2, 3, 0), (8, 5, 2), (3, 8, 3)), "check-")


def _fit(fit=FIT, held_out=CHECK, **changes):
    evidence = LandmarkReviewEvidence(
        changes.pop("measurement_frame_id", "measured-face-frame"),
        changes.pop("fit_evidence_id", "measured-fit-pins"),
        changes.pop("held_out_evidence_id", "measured-holdout-pins"),
        changes.pop("max_registration_error_mm", 0.1),
    )
    kwargs = {"mesh_sha256": SOURCE_HASH, "scale": SCALE, "evidence": evidence}
    return register_club_mesh_landmarks(fit, held_out, **{**kwargs, **changes})


def test_exact_proper_transform_preserves_scale_and_provenance():
    result = _fit()
    assert result.mm_per_source_unit == FACTOR
    np.testing.assert_allclose(result.mesh_to_face_after_scaling.rotation, ROTATION, atol=1e-12)
    np.testing.assert_allclose(
        result.mesh_to_face_after_scaling.translation_mm, TRANSLATION, atol=1e-12
    )
    assert np.linalg.det(result.mesh_to_face_after_scaling.rotation) == pytest.approx(1.0)
    np.testing.assert_allclose(result.apply_to_source(np.array([[2, 8, 5]])), [[-16, -8, 34.5]])
    assert result.fit_max_error_mm < 1e-12
    assert result.held_out_max_error_mm < 1e-12
    assert result.mesh_sha256 == SOURCE_HASH
    assert result.measurement_frame_id == "measured-face-frame"
    assert result.scale_evidence_id == "caliper-scale"
    assert result.fit_landmark_ids == tuple(pair.landmark_id for pair in FIT)
    assert result.held_out_landmark_ids == tuple(pair.landmark_id for pair in CHECK)
    assert not result.physically_validated and not result.metric_impact_ready
    assert asdict(result)["physically_validated"] is False
    assert asdict(result)["metric_impact_ready"] is False


def test_small_held_out_noise_checks_but_does_not_move_fit():
    noisy = replace(CHECK[0], face_xyz_mm=tuple(np.array(CHECK[0].face_xyz_mm) + [0.05, 0, 0]))
    result = _fit(held_out=(noisy, *CHECK[1:]))
    assert result.held_out_max_error_mm == pytest.approx(0.05)
    assert result.fit_max_error_mm < 1e-12


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"mesh_sha256": "c" * 64}, "must match"),
        ({"mesh_sha256": "no-digest"}, "SHA-256"),
        ({"scale": replace(SCALE, check=replace(SCALE.check, measured_mm=41))}, "disagrees"),
        (
            {"scale": replace(SCALE, check=MeasuredMeshSpan(((30, 0, 0), (30, 12, 0)), 30))},
            "four distinct",
        ),
        ({"fit_evidence_id": "caliper-scale"}, "separate evidence"),
        ({"held_out_evidence_id": "measured-fit-pins"}, "separate evidence"),
        ({"max_registration_error_mm": float("inf")}, "error budget"),
        ({"max_registration_error_mm": True}, "error budget"),
    ],
)
def test_invalid_evidence_or_scale_is_rejected(kwargs, message):
    with pytest.raises(ValueError, match=message):
        _fit(**kwargs)


def test_reflected_3d_correspondence_is_rejected():
    mirrored = ROTATION @ np.diag([1, 1, -1])
    fit = _pairs(tuple(pair.source_xyz for pair in FIT), "fit-", mirrored)
    held_out = _pairs(tuple(pair.source_xyz for pair in CHECK), "check-", mirrored)
    with pytest.raises(ValueError, match="reflection"):
        _fit(fit, held_out)


def test_coplanar_or_nearly_coplanar_fit_is_rejected():
    for height in (0, 0.002):
        fit = _pairs(((0, 0, 0), (8, 0, 0), (0, 12, 0), (7, 9, height)), "fit-")
        with pytest.raises(ValueError, match="three independent"):
            _fit(fit)


def test_collinear_held_out_is_rejected():
    held_out = _pairs(((1, 1, 1), (2, 2, 2), (3, 3, 3)), "check-")
    with pytest.raises(ValueError, match="two independent"):
        _fit(held_out=held_out)


def test_held_out_cannot_reuse_fit_labels_positions_or_scale():
    with pytest.raises(ValueError, match="distinct in ID"):
        _fit(held_out=(replace(CHECK[0], landmark_id=FIT[0].landmark_id), *CHECK[1:]))
    with pytest.raises(ValueError, match="distinct in ID"):
        _fit(held_out=(replace(CHECK[0], source_xyz=FIT[0].source_xyz), *CHECK[1:]))
    with pytest.raises(ValueError, match="distinct measured positions"):
        _fit(held_out=(replace(CHECK[0], face_xyz_mm=FIT[0].face_xyz_mm), *CHECK[1:]))
    with pytest.raises(ValueError, match="cannot also establish or check the scale"):
        _fit(held_out=(*_pairs((SCALE.check.endpoints[0],), "span-"), *CHECK[1:]))


def test_fit_and_independent_held_out_check_enforce_pointwise_budget():
    wrong_size = tuple(
        replace(pair, face_xyz_mm=tuple(FACTOR * 1.05 * ROTATION @ pair.source_xyz + TRANSLATION))
        for pair in FIT
    )
    with pytest.raises(ValueError, match="Fit geometry disagrees"):
        _fit(wrong_size)
    incorrect = replace(CHECK[0], face_xyz_mm=tuple(np.array(CHECK[0].face_xyz_mm) + [0, -1, 0]))
    with pytest.raises(ValueError, match="Held-out geometry disagrees"):
        _fit(held_out=(incorrect, *CHECK[1:]))


def test_right_anatomical_registration_returns_requested_coordinate_basis_to_sole_consumers():
    def anatomical(pairs):
        return tuple(replace(p, face_xyz_mm=(-p.face_xyz_mm[0], *p.face_xyz_mm[1:]))
                     for p in pairs)
    measured = LandmarkReviewEvidence("right-face", "fit", "check", .1, face_handedness="right")
    result = _fit(anatomical(FIT), anatomical(CHECK), evidence=measured)
    assert np.linalg.det(result.mesh_to_face_after_scaling.rotation) == pytest.approx(1.0)
    np.testing.assert_allclose(result.apply_to_source(np.array([[2, 8, 5]])), [[16, -8, 34.5]])
    assert result.held_out_max_error_mm < 1e-12
