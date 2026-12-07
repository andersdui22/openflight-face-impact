"""Synthetic cameras only; none of these numbers are physical ELP results."""

from dataclasses import replace
from hashlib import sha256

import numpy as np
import pytest

from openflight.camera.checkerboard_calibration import CheckerboardCalibration
from openflight.camera.rigid_frame import RigidFrameTransform
from openflight.camera.static_camera_pair_review import StaticCameraOptics
from openflight.camera.stationary_multiview_geometry import (
    BALL_RADIUS_MM,
    InstallationCamera,
    StationaryCenterView,
    StationaryReviewLimits,
    project_installation_center,
    review_stationary_installation_ball,
)


def make_camera(name, at, size, focal):
    at = np.asarray(at, dtype=float)
    z = np.array([45., 100., BALL_RADIUS_MM]) - at
    z /= np.linalg.norm(z)
    x = np.cross([0, 1, 0], z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    cal = CheckerboardCalibration(size, np.array([[focal, 0, size[0] / 2], [0, focal, size[1] / 2], [0, 0, 1]]),
                                  np.array([-.10, .02, .001, -.003, .0]), 0, ())
    return InstallationCamera(StaticCameraOptics(name, str(size), "optics-v1", cal),
                              RigidFrameTransform(np.column_stack((x, y, z)), at), .4)


def observed(c, point, diameter=13.0):
    name = c.optics.camera_id
    return StationaryCenterView((name, c.optics.mode_id, c.optics.calibration_revision),
                                project_installation_center(point, c), .15,
                                tuple(sha256(f"{name}-{i}".encode()).hexdigest() for i in range(4)), True, diameter)


@pytest.fixture
def rig():
    target = np.array([127., 186., BALL_RADIUS_MM])
    a = make_camera("elp", [100, -2050, 2520], (640, 480), 2000)
    b = make_camera("ceilingA", [15, 50, 2400], (1920, 1080), 1500)
    c = make_camera("ceilingB", [1110, 500, 1980], (1920, 1080), 1550)
    return target, [(q, observed(q, target)) for q in (a, b, c)]


def solve(pairs, **kw):
    args = dict(fixed_installation_reviewed=True, same_unmoved_ball_confirmed=True,
                safe_mat_xyxy_mm=(-500., -250., 750., 600.),
                limits=StationaryReviewLimits(8., 4., 5., .6))
    args.update(kw)
    return review_stationary_installation_ball(pairs, **args)


def test_diameter_disagreement_is_diagnostic_and_three_views_can_fuse(rig):
    target, pairs = rig
    out = solve(pairs)
    assert out.center_mat_mm == pytest.approx(target, abs=1e-6)
    assert out.unconstrained_center_mat_mm == pytest.approx(target, abs=1e-6)
    assert out.radius_mm == pytest.approx(21.335)
    assert out.diagnostic_diameter_px[0][0] == 13
    assert out.diagnostic_diameter_px[0][1] > 24
    assert 0 < out.geometry_spread_mm < 4
    assert not (out.physically_validated or out.exposure_sync_verified or out.eligible_for_live_impact)


def test_move_ball_and_keep_same_installation_with_one_or_two_cameras(rig):
    _, pairs = rig
    point = (-170., 80., BALL_RADIUS_MM)
    for count in (1, 2):
        out = solve([(c, observed(c, point, None)) for c, _ in pairs[:count]])
        assert out.center_mat_mm == pytest.approx(point, abs=1e-6)
        assert (out.parallax_deg is None) == (count == 1)


def test_cannot_average_away_wrong_height_or_move_between_views(rig):
    target, pairs = rig
    b = pairs[1][0]
    lifted = [(c, observed(c, target + [0, 0, 32])) for c, _ in pairs]
    shifted = pairs[:1] + [(b, observed(b, target + [33, 12, 0]))] + pairs[2:]
    for bad in (lifted, shifted):
        with pytest.raises(ValueError, match="raised mat plane"):
            solve(bad)


def test_no_stereo_for_coincident_or_repeated_view(rig):
    _, pairs = rig
    c, view = pairs[0]
    renamed = replace(c, optics=replace(c.optics, camera_id="coincident"))
    fake = replace(view, binding=("coincident", *view.binding[1:]))
    with pytest.raises(ValueError, match="Images reused"):
        solve([(c, view), (renamed, fake)])
    fake = replace(fake, original_hashes=tuple(sha256(str(i).encode()).hexdigest() for i in range(3)))
    with pytest.raises(ValueError, match="parallax"):
        solve([(c, view), (renamed, fake)])


def test_reject_mismatch_roi_outside_and_unsupported_stationarity(rig):
    _, pairs = rig
    c, view = pairs[0]
    with pytest.raises(ValueError, match="exact physical camera"):
        solve([(c, replace(view, binding=("elp", view.binding[1], "stale")))])
    with pytest.raises(ValueError, match="independent evidence"):
        solve([(c, replace(view, resting_evidence=False))])
    with pytest.raises(ValueError, match="support area"):
        solve(pairs, safe_mat_xyxy_mm=(-500., -250., 140., 600.))
    with pytest.raises(ValueError, match="fixed installation"):
        solve(pairs, fixed_installation_reviewed=False)


def test_synthetic_elp_and_1080p_images_end_to_end(rig):
    from openflight.camera.stationary_multiview_ball_image import observe_stationary_ball_image

    truth, pairs = rig
    views = []
    rng = np.random.default_rng(42)
    for c, fixture in pairs[:2]:
        expected_xy = fixture.center_projection_px
        # The ELP silhouette is deliberately too narrow; position is still
        # supported by the separate camera and the synthetic installed plane.
        r_px = 11. if c.optics.camera_id == "elp" else 13.5
        w, h = c.optics.optics.image_size
        frames = []
        x0, y0 = (int(value) - 30 for value in expected_xy)
        y, x = np.indices((60, 60), dtype=np.float64)
        radius = np.hypot(x + x0 - expected_xy[0], y + y0 - expected_xy[1])
        edge = np.clip((r_px - radius) / 2 + .5, 0, 1)
        for _ in range(9):
            frame = np.full((h, w), 30, dtype=np.uint8)
            region = 30 + 90 * edge + rng.normal(0, .9, edge.shape)
            frame[y0:y0 + 60, x0:x0 + 60] = np.uint8(region)
            frames.append(frame)
        measured = observe_stationary_ball_image(
            frames, search_center_xy_px=expected_xy, radius_range_px=(8., 17.),
        )
        views.append((c, replace(
            fixture, center_projection_px=measured.silhouette_center_px,
            center_error_px=max(.35, measured.center_repeatability_px),
            original_hashes=measured.original_luma_sha256,
            apparent_diameter_px=measured.apparent_diameter_px,
        )))
    result = solve(views)
    assert result.center_mat_mm == pytest.approx(truth, abs=1.)
    assert abs(result.diagnostic_diameter_px[0][0] - result.diagnostic_diameter_px[0][1]) > 3.
    assert result.geometry_spread_mm < 4.


def test_reuses_checked_relative_camera_pair_without_changing_primary_optics(rig):
    from openflight.camera.checkerboard_calibration import Checkerboard
    from openflight.camera.static_camera_pair_review import (
        StaticBoardPairScore,
        StaticCameraPairReview,
    )
    from openflight.camera.stationary_multiview_geometry import add_reviewed_secondary_camera

    target, [(primary, left), (actual, right), _] = rig
    relative = actual.mat_from_camera.inverse().compose(primary.mat_from_camera)
    scores = tuple(StaticBoardPairScore(str(i), str(i), str(i+20), .1, .2) for i in range(5))
    pair = StaticCameraPairReview(left.binding, right.binding, Checkerboard(9, 6, 20), relative,
                                  scores[:3], scores[3:])
    generated = add_reviewed_secondary_camera(primary, actual.optics, pair, world_error_budget_mm=.6)
    assert generated.mat_from_camera.translation_mm == pytest.approx(actual.mat_from_camera.translation_mm)
    output = solve([(primary, left), (generated, right)])
    assert output.center_mat_mm == pytest.approx(target, abs=1e-6)
    assert output.source_bindings == (left.binding, right.binding)
    with pytest.raises(ValueError, match="exact independently"):
        add_reviewed_secondary_camera(primary, replace(actual.optics, calibration_revision="changed"), pair,
                                      world_error_budget_mm=.6)
