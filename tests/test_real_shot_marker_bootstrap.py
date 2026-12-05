"""Synthetic reprojection consensus, never physical marker ground truth."""

from dataclasses import replace

import numpy as np
import pytest
import test_real_shot_multiview_calibration as fixture

from openflight.camera.real_shot_marker_bootstrap import bootstrap_registered_marker_prefill
from openflight.camera.real_shot_marker_correspondence import UnlabelledMarkerView


def _scene(count=5, depth=True):
    points, fit, _ = fixture._case(count, depth)
    targets = [
        UnlabelledMarkerView(
            view.view_id, view.image_size, view.board_pixels_px,
            np.asarray(list(view.marker_pixels_px.values())),
        ) for view in fit[1:]
    ]
    return points, fit[0], targets


def _solve(anchor, targets, **overrides):
    limits = dict(max_board_rms_px=.25, max_reprojection_error_px=1.5,
                  min_assignment_margin_px=.5, min_ray_angle_deg=5.)
    limits.update(overrides)
    return bootstrap_registered_marker_prefill(
        fixture.CAMERA, fixture.BOARD, anchor, targets, **limits,
    )


@pytest.mark.parametrize(("count", "depth"), [(4, False), (5, True)])
def test_matches_shuffled_observed_pixels_without_assuming_a_face_shape(count, depth):
    _, anchor, views = _scene(count, depth)
    shuffled = [
        replace(view, marker_candidate_pixels_px=np.vstack((
            view.marker_candidate_pixels_px[::-1], [50, 50],
        ))) for view in views
    ]
    result = _solve(anchor, shuffled)
    assert not result.abstentions
    assert not result.physically_validated
    assert result.independent_held_out_required
    assert len(result.suggested_observations) == 3 * count
    by_view = {view.view_id: view for view in shuffled}
    for item in result.suggested_observations:
        assert item.candidate_index == count - 1 - int(item.marker_id[-1])
        assert item.pixel_xy == tuple(by_view[item.view_id].marker_candidate_pixels_px[item.candidate_index])


def test_occlusion_without_enough_other_views_abstains():
    _, anchor, views = _scene()
    views[:2] = [
        replace(view, marker_candidate_pixels_px=view.marker_candidate_pixels_px[1:])
        for view in views[:2]
    ]
    result = _solve(anchor, views)
    assert result.abstentions == (("dot-0", "insufficient_diverse_consensus"),)
    assert {item.marker_id for item in result.suggested_observations} == {
        "dot-1", "dot-2", "dot-3", "dot-4",
    }


def test_short_geometric_baseline_abstains():
    _, anchor, views = _scene()
    result = _solve(anchor, views, min_ray_angle_deg=44)
    assert not result.suggested_observations
    assert len(result.abstentions) == 5


def test_rival_depth_compatible_with_all_views_is_not_silently_selected():
    points, anchor, views = _scene()
    cv = fixture.cv
    rotation, translation = fixture.POSES[0]
    origin = -cv.Rodrigues(np.asarray(rotation))[0].T @ np.asarray(translation)
    rival = origin + (points[0] - origin) * 1.15
    for index, view in enumerate(views, start=1):
        rvec, tvec = fixture.POSES[index]
        pixel, _ = cv.projectPoints(
            rival.reshape(1, 3), np.asarray(rvec, dtype=float), np.asarray(tvec, dtype=float),
            fixture.CAMERA.camera_matrix, fixture.CAMERA.distortion,
        )
        views[index - 1] = replace(view, marker_candidate_pixels_px=np.vstack((
            view.marker_candidate_pixels_px, pixel.ravel(),
        )))
    result = _solve(anchor, views)
    assert result.abstentions == (("dot-0", "rival_geometric_assignments"),)
    assert len(result.suggested_observations) == 12


def test_duplicate_checkerboard_projection_is_not_another_view():
    _, anchor, views = _scene()
    views[0] = replace(views[0], board_pixels_px=anchor.board_pixels_px)
    with pytest.raises(ValueError, match="distinct fit views"):
        _solve(anchor, views)


def test_only_one_target_cannot_supply_a_fit_trio():
    _, anchor, views = _scene()
    with pytest.raises(ValueError, match="two to eight"):
        _solve(anchor, views[:1])


def test_two_models_cannot_share_a_candidate(monkeypatch):
    from openflight.camera import real_shot_marker_bootstrap as bootstrap

    _, anchor, views = _scene()

    def overlaps(label, _):
        index = "0" if label in ("dot-0", "dot-1") else label[-1]
        return ((0, label), (1, index), (2, index)), ""

    monkeypatch.setattr(bootstrap, "_solve_label", overlaps)
    result = _solve(anchor, views)
    assert result.abstentions == (("dot-0", "shared_candidate"), ("dot-1", "shared_candidate"))
    assert len(result.suggested_observations) == 6
