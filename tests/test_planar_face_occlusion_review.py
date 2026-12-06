"""Ray ordering tests for a separately prepared face and sphere hypothesis."""

from dataclasses import replace

import numpy as np
import pytest
from test_real_shot_live_metric_profile import _setup

from openflight.camera.planar_face_occlusion_review import review_planar_face_depth
from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile
from openflight.camera.rigid_frame import RigidFrameTransform


def _scene(curved=False):
    profile = prepare_live_metric_profile(*_setup(curved))
    return replace(profile, outline_xy_mm=((-10, -14), (10, -14), (10, 14), (-10, 14)))


def _review(depth, *, profile=None, points=((320, 240), (343, 240), (420, 240))):
    pose = RigidFrameTransform(np.diag([1., -1., -1.]), np.array([0., 0., depth]))
    return review_planar_face_depth(
        profile or _scene(), pose, np.array([0., 0., 410.]), points,
        depth_margin_mm=2., outline_margin_mm=.5,
    )


def test_face_contains_only_supported_nearer_rays_not_the_whole_search_area():
    value = _review(370.)
    assert value.ray_statuses == (
        "face_ahead_in_model", "outside_face_outline", "outside_ball_sphere_model",
    )
    assert value.face_ahead_count == 1
    assert value.physically_validated is False
    assert value.observed_occlusion is False


@pytest.mark.parametrize("depth,outcome", [
    (388., "depth_order_unresolved"),
    (405., "depth_order_unresolved"),
    (435., "ball_ahead_in_model"),
])
def test_depth_margin_prevents_circular_clearing_of_uncertain_edge(depth, outcome):
    result = _review(depth, points=((320, 240),))
    assert result.ray_statuses == (outcome,)
    assert result.face_ahead_count == 0


def test_a_curved_clubface_cannot_be_assumed_planar():
    with pytest.raises(ValueError, match="planar"):
        _review(370., profile=_scene(True))
