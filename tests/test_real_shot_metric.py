"""Known geometric fixtures only, not physical accuracy evidence."""

import numpy as np
import pytest

from openflight.camera.club_face_model import ClubFaceModel, ClubFamily, FaceSurface
from openflight.camera.real_shot_metric import ContactHypothesis, estimate_face_impact
from openflight.camera.rigid_frame import RigidFrameTransform

OUTLINE = [(-40, -25), (40, -25), (40, 25), (-40, 25)]
RADIUS = 21.335
POSE = RigidFrameTransform(
    [[0, 0, 1], [1, 0, 0], [0, 1, 0]], [10, 40, 300],
)


def _face(curved=False):
    if curved:
        return ClubFaceModel(
            ClubFamily.DRIVER, "fixture", FaceSurface.CURVED, 80., 50., 270., 240.,
            "synthetic measured-shape fixture",
        )
    return ClubFaceModel(
        ClubFamily.IRON, "fixture", FaceSurface.PLANAR, 80., 50.,
        evidence_source="synthetic measured-shape fixture",
    )


def _hypothesis(x, y, curved=False, gap=0):
    if curved:
        sx, sy = np.sqrt(270**2 - x**2), np.sqrt(240**2 - y**2)
        point = np.array([x, y, sx - 270 + sy - 240])
        normal = np.array([x / sx, y / sy, 1.])
        normal /= np.linalg.norm(normal)
    else:
        point = np.array([x, y, 0])
        normal = np.array([0, 0, 1])
    center = point + (RADIUS + gap) * normal
    return ContactHypothesis(POSE, POSE.apply(center[None, :])[0])


def _solve(face, nominal, alternatives, **overrides):
    options = dict(tangency_tolerance_mm=0.25, max_spread_mm=2.)
    options.update(overrides)
    return estimate_face_impact(face, OUTLINE, RADIUS, nominal, alternatives, **options)


@pytest.mark.parametrize("curved", [False, True])
def test_known_contact_point_with_rigid_pose_and_evidenced_scenarios(curved):
    nominal = _hypothesis(12, -9, curved)
    others = [_hypothesis(11, -9, curved), _hypothesis(12, -8, curved)]
    result = _solve(_face(curved), nominal, others)
    assert result is not None
    assert (result.x_mm, result.y_mm, result.radial_mm) == pytest.approx((12., -9., 15.))
    assert result.x_bounds_mm == pytest.approx((11., 12.))
    assert result.y_bounds_mm == pytest.approx((-9., -8.))
    assert result.radial_bounds_mm == pytest.approx((np.hypot(11., 9.), 15.))
    assert result.xyz_camera_mm[2] == pytest.approx(291.)
    assert result.hypothesis_count == 3
    assert result.physically_validated is False


@pytest.mark.parametrize("gap", [-RADIUS, -1.0, 0.9])
def test_abstains_when_not_tangent_to_front_surface(gap):
    assert _solve(_face(), _hypothesis(1, 2, gap=gap), [
        _hypothesis(1, 2), _hypothesis(1, 3),
    ]) is None


@pytest.mark.parametrize("curved", [False, True])
def test_no_answer_for_boundary_or_uncertain_hypothesis(curved):
    options = [_hypothesis(39, 3, curved), _hypothesis(40, 3, curved)]
    assert _solve(_face(curved), _hypothesis(39, 2, curved), options) is None
    options = [_hypothesis(12, 3, curved), _hypothesis(17, 3, curved)]
    assert _solve(_face(curved), _hypothesis(14, 2, curved), options) is None


def test_insufficient_uncertainty_evidence_cannot_be_filled_with_zero():
    nominal = _hypothesis(12, 2)
    assert _solve(_face(), nominal, []) is None
    assert _solve(_face(), nominal, [nominal, nominal]) is None


def test_model_requires_measured_bulge_and_roll():
    unmeasured = ClubFaceModel(
        ClubFamily.DRIVER, "unknown radii", FaceSurface.CURVED, 80., 50.,
        evidence_source="unavailable curvature fixture",
    )
    assert _solve(unmeasured, _hypothesis(2, 1), [_hypothesis(3, 1), _hypothesis(2, 2)]) is None


def test_invalid_outline_rejected_without_reporting_a_measurement():
    invalid = [(-40, -25), (40, 25), (-40, 25), (40, -25)]
    nominal = _hypothesis(5, 4)
    others = [_hypothesis(6, 4), _hypothesis(5, 5)]
    assert estimate_face_impact(
        _face(), invalid, RADIUS, nominal, others,
        tangency_tolerance_mm=0.2, max_spread_mm=2,
    ) is None
