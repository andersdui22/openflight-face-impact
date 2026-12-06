"""Known first contact followed by lateral ball motion, not measured camera timing."""

from dataclasses import replace

import cv2 as cv
import numpy as np
import pytest
from test_real_shot_live_metric_profile import _setup
from test_real_shot_pose_3d import ROTATION, TRANSLATION

from openflight.camera.contact_ball_motion_review import review_contact_ball_motion
from openflight.camera.real_shot_live_metric import _endpoint
from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile
from openflight.camera.real_shot_metric import ContactHypothesis
from openflight.camera.real_shot_tracking import _shot_ball
from openflight.camera.rigid_frame import RigidFrameTransform

# pylint: disable=no-member,protected-access


def scene(curved=False, outgoing_x=6., offset_x=0., approach=(0., 0., 3.)):
    profile = replace(prepare_live_metric_profile(*_setup(curved)), face_handedness="left",
                      ball_radius_mm=21.35)
    x, y = offset_x, 7. if curved else 0.
    if curved:
        rx, ry = profile.face.bulge_radius_mm, profile.face.roll_radius_mm
        qx, qy = np.sqrt(rx**2 - x**2), np.sqrt(ry**2 - y**2)
        point = np.array([x, y, qx - rx + qy - ry])
        normal = np.array([x / qx, y / qy, 1.])
        normal /= np.linalg.norm(normal)
    else:
        point, normal = np.array([x, y, 0.]), np.array([0., 0., 1.])
    middle = np.array([0., 0., 430.])
    center = middle + point + profile.ball_radius_mm * normal
    before = ContactHypothesis(RigidFrameTransform(np.eye(3), middle - approach), center)
    after = ContactHypothesis(
        RigidFrameTransform(np.eye(3), middle + approach), center + (outgoing_x, 0., 0.),
    )
    return profile, before, after


@pytest.mark.parametrize("hand, expected_old_x", [("left", 3.), ("right", -3.)])
def test_lateral_outgoing_motion_cannot_retroactively_move_stationary_ball(hand, expected_old_x):
    profile, before, after = scene()
    result = review_contact_ball_motion(replace(profile, face_handedness=hand), before, after)
    assert result.stationary.impact.x_mm == pytest.approx(0.)
    assert result.endpoint_chord.impact.x_mm == pytest.approx(expected_old_x, abs=1e-6)
    assert result.model_comparison == "disjoint_phase_scenarios"
    assert result.stationary_center_bound is None
    assert result.physically_validated is False
    assert result.sensor_contact_time_known is False


def test_curved_known_offset_contact_is_recovered_without_moving_ball_early():
    result = review_contact_ball_motion(*scene(curved=True, offset_x=11.), center_error_mm=.2)
    assert result.stationary.impact.x_mm == pytest.approx(11., abs=1e-6)
    assert result.stationary.impact.y_mm == pytest.approx(7., abs=1e-6)
    assert abs(result.endpoint_chord.impact.x_mm - 11.) > 2.0
    assert result.stationary_center_bound is None
    assert result.bound_status == "requires_fixed_orientation_planar_face"


def test_stationary_model_may_cross_when_chord_is_withheld_but_does_not_authorize_output():
    result = review_contact_ball_motion(*scene(outgoing_x=12.))
    assert result.stationary.impact.x_mm == 0.
    assert result.endpoint_chord.impact is None
    assert result.model_comparison == "one_model_withheld"


def test_departing_club_has_no_crossing_and_does_not_get_a_bound():
    profile, before, after = scene(approach=(0., 0., -3.))
    result = review_contact_ball_motion(profile, before, after, center_error_mm=.2)
    assert result.stationary.impact is None and result.endpoint_chord.impact is None
    assert result.model_comparison == "both_models_withheld"
    assert result.stationary_center_bound is None


def test_independent_ball_center_error_amplifies_with_oblique_approach():
    profile, before, after = scene(outgoing_x=0., approach=(4.5, 0., 3.))
    result = review_contact_ball_motion(profile, before, after, center_error_mm=.2)
    bound = result.stationary_center_bound
    assert result.model_comparison == "overlapping_phase_scenarios"
    assert bound.x_bounds_mm == pytest.approx((-np.hypot(1., 1.5) * .2, np.hypot(1., 1.5) * .2))
    assert bound.y_bounds_mm == pytest.approx((-.2, .2))
    assert bound.max_xy_shift_mm == pytest.approx(np.hypot(1., 1.5) * .2)
    rng = np.random.default_rng(42)
    for center_delta in rng.normal(size=(64, 3)):
        delta = center_delta * .2 / np.linalg.norm(center_delta)
        point_xy = delta[:2] - np.array([1.5, 0.]) * delta[2]
        assert bound.x_bounds_mm[0] <= point_xy[0] <= bound.x_bounds_mm[1]
        assert bound.y_bounds_mm[0] <= point_xy[1] <= bound.y_bounds_mm[1]
        assert np.linalg.norm(point_xy) <= bound.max_xy_shift_mm


@pytest.mark.parametrize("error", [0., -1., float("inf"), True, "0.2"])
def test_a_center_error_bound_must_be_an_independent_positive_numeric_input(error):
    with pytest.raises(ValueError, match="ball-center error"):
        review_contact_ball_motion(*scene(), center_error_mm=error)


def test_center_bound_is_withheld_if_contact_bracket_can_be_lost():
    result = review_contact_ball_motion(*scene(), center_error_mm=2.7)
    assert result.stationary.impact is not None
    assert result.stationary_center_bound is None
    assert result.bound_status == "bound_does_not_preserve_approach_crossing"

def test_large_phase_sensitivity_is_still_withheld_with_an_independent_ball_bound():
    result = review_contact_ball_motion(
        *scene(outgoing_x=0., approach=(6.3, 0., 3.)), center_error_mm=.1,
    )
    assert result.stationary.impact is None
    assert result.stationary_center_bound is None


def _render_rim(center, radius, profile):
    axis = center / np.linalg.norm(center)
    right = np.cross((0., 1., 0.), axis)
    right /= np.linalg.norm(right)
    down = np.cross(axis, right)
    angles = np.linspace(0, 2 * np.pi, 96, endpoint=False)
    half = np.arcsin(radius / np.linalg.norm(center))
    rays = np.cos(half) * axis + np.sin(half) * (
        np.cos(angles)[:, None] * right + np.sin(angles)[:, None] * down
    )
    matrix, lens = profile.calibration.camera_matrix, profile.calibration.distortion
    return cv.projectPoints(rays, np.zeros(3), np.zeros(3), matrix, lens)[0].reshape(-1, 2)


def _observe_contact(profile, translation, center):
    image = np.full((480, 640), 26, np.uint8)
    rim = _render_rim(center, profile.ball_radius_mm, profile)
    cv.fillConvexPoly(image, np.rint(rim).astype(np.int32), 195)
    pixel, _ = cv.projectPoints(
        np.asarray(profile.marker_xyz_mm, dtype=float), cv.Rodrigues(ROTATION)[0],
        translation, profile.calibration.camera_matrix, profile.calibration.distortion,
    )
    seen = pixel.reshape(-1, 2)
    for x, y in np.rint(seen).astype(int):
        cv.circle(image, (x, y), 2, 245, -1)
    ball, source = _shot_ball(image, 100, 160)
    assert source == "configured"
    marker_rows = {
        "marker_evidence": ["observed"] * len(seen), "observed": [True] * len(seen),
        "positions_px": seen.tolist(),
    }
    endpoints, fit, rim_samples = _endpoint(profile, image, ball, ball["radius"], marker_rows)
    assert fit["optical_rim_samples"] == len(rim_samples) > 4
    return ContactHypothesis(*endpoints)


def test_comparison_uses_original_luminance_and_calibrated_pose_solver():
    profile, _, _ = scene()
    center = ROTATION @ np.array([12., -9., profile.ball_radius_mm]) + TRANSLATION
    before = _observe_contact(profile, TRANSLATION + ROTATION @ np.array([0., 0., -9.]), center)
    outgoing = center + ROTATION @ np.array([6., 0., 0.])
    after = _observe_contact(profile, TRANSLATION + ROTATION @ np.array([0., 0., 9.]), outgoing)
    result = review_contact_ball_motion(profile, before, after)
    assert result.stationary.impact.x_mm == pytest.approx(12., abs=1.)
    assert result.stationary.impact.y_mm == pytest.approx(-9., abs=1.)
    assert result.endpoint_chord.impact.x_mm - result.stationary.impact.x_mm > 2.


def test_center_bound_is_withheld_if_error_can_reach_outline():
    result = review_contact_ball_motion(
        *scene(outgoing_x=0., offset_x=39.8), center_error_mm=.3,
    )
    assert result.stationary.impact.x_mm == pytest.approx(39.8)
    assert result.stationary_center_bound is None
    assert result.bound_status == "bound_can_leave_measured_front_face"
