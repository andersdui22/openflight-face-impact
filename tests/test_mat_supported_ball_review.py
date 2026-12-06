"""Independent mat constraint on an already reviewed stationary-ball ray."""

from dataclasses import replace

import numpy as np
import pytest

from openflight.camera.ground_impact import GroundReference
from openflight.camera.mat_supported_ball_review import compare_mat_supported_ball
from openflight.camera.recorded_ground_address_ball import GroundAddressBallReview

RADIUS = 21.35


def _optical(centre):
    plane = np.array([0., 130., 0.])
    normal = np.array([0., -1., 0.])
    return GroundAddressBallReview(
        GroundReference(plane, normal, np.array([1., 0., 0.]), centre, 1.),
        "ball-clip", (1, 2, 3), ("a" * 64, "b" * 64, "c" * 64),
        "d" * 64, "plane-clip", "e" * 64, RADIUS, .5,
        float((centre - plane) @ normal), .001,
    )


def test_known_mat_supported_centre_and_optical_estimate_remain_separate():
    exact = np.array([11., 130. - RADIUS, 390.])
    biased = exact * 1.005
    source = _optical(biased.copy())
    value = compare_mat_supported_ball(source, resting_on_reviewed_mat=True, max_disagreement_mm=3.)
    assert value.mat_constrained_center_mm == pytest.approx(exact)
    assert value.optical_center_mm == pytest.approx(biased)
    assert value.range_disagreement_mm == pytest.approx(np.linalg.norm(exact - biased))
    assert value.frame_sha256 == source.frame_sha256
    assert value.optics_sha256 == source.optics_candidate_file_sha256
    assert value.physically_validated is False
    assert source.reference.stationary_ball_center_mm == pytest.approx(biased)


@pytest.mark.parametrize("excuse,reason", [
    ("unconfirmed", "rested"),
    ("tee", "disagree"),
    ("glancing", "oblique"),
    ("camera_below", "front"),
])
def test_does_not_force_a_teed_or_unobservable_ball_to_the_mat(excuse, reason):
    centre = np.array([11., 130. - RADIUS, 390.])
    if excuse == "tee":
        centre[1] -= 18.
    if excuse == "glancing":
        centre[2] *= 5.
    source = _optical(centre)
    if excuse == "camera_below":
        source = replace(source, reference=replace(source.reference, plane_origin_mm=np.array([0., 5., 0.])))
    with pytest.raises(ValueError, match=reason):
        compare_mat_supported_ball(
            source, resting_on_reviewed_mat=excuse != "unconfirmed", max_disagreement_mm=3.,
        )


def test_mat_check_consumes_the_exact_receipts_from_generated_raw_ground_frames():
    from test_recorded_ground_address_ball import _fixture

    from openflight.camera.recorded_ground_address_ball import review_recorded_ground_address_ball

    stream, manifest, plane, inputs = _fixture()
    plane = replace(plane, origin_camera_mm=(0., 0., 432.))
    optical = review_recorded_ground_address_ball(stream, manifest, plane, inputs)
    both = compare_mat_supported_ball(optical, resting_on_reviewed_mat=True, max_disagreement_mm=8.)
    assert both.mat_constrained_center_mm[2] == pytest.approx(432. - inputs.measured_ball_radius_mm)
    assert both.frame_sha256 == inputs.frame_sha256
    assert both.mat_frame_sha256 == plane.frame_sha256
    assert both.optics_sha256 == plane.optics_candidate_file_sha256
