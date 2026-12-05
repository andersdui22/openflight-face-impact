"""Known-geometry tests of marker correspondence, not tracker qualification."""

from dataclasses import replace

import numpy as np
import pytest
import test_real_shot_multiview_calibration as reference

from openflight.camera.real_shot_marker_correspondence import (
    UnlabelledMarkerView,
    associate_registered_candidates,
)


def _scene(count=5, depth=True):
    points, fit, validation = reference._case(count, depth)
    geometry = reference._solve(fit, validation)
    kwargs = (
        np.array([-.10, .18, .07]), np.array([-48., -53, 465]),
        reference.CAMERA.camera_matrix, reference.CAMERA.distortion,
    )
    corners, _ = reference.cv.projectPoints(reference.BOARD.object_points(), *kwargs)
    pixels, _ = reference.cv.projectPoints(points, *kwargs)
    target = UnlabelledMarkerView(
        "independent target", reference.SIZE, corners.reshape(-1, 2), pixels.reshape(-1, 2)
    )
    return geometry, fit[0], target


def _match(geometry, anchor, target):
    return associate_registered_candidates(
        reference.CAMERA, reference.BOARD, geometry, anchor, target,
        max_board_rms_px=0.20, max_assignment_error_px=2.0, min_assignment_margin_px=0.50,
    )


@pytest.mark.parametrize(("count", "depth"), [(4, False), (5, True)])
def test_matches_shuffled_observations_and_ignores_clutter(count, depth):
    geometry, anchor, target = _scene(count, depth)
    shifted = target.marker_candidate_pixels_px[::-1] + np.array([.15, -.20])
    candidates = np.vstack((shifted, [70.0, 60.0]))
    result = _match(geometry, anchor, replace(target, marker_candidate_pixels_px=candidates))
    assert tuple(item.marker_id for item in result.matches) == geometry.marker_ids
    assert tuple(item.candidate_index for item in result.matches) == tuple(range(count - 1, -1, -1))
    for item in result.matches:
        assert item.pixel_xy == tuple(candidates[item.candidate_index])
        assert item.reprojection_error_px == pytest.approx(.25, abs=1e-4)
    assert not result.abstentions
    assert result.unmatched_candidate_indexes == (count,)
    assert result.board_rms_px < 1e-4
    assert not result.physically_validated


def test_abstains_when_an_observation_is_missing():
    geometry, anchor, target = _scene()
    partial = replace(target, marker_candidate_pixels_px=target.marker_candidate_pixels_px[1:])
    result = _match(geometry, anchor, partial)
    assert len(result.matches) == 4
    assert result.abstentions == (("dot-0", "no_candidate_within_gate"),)
    assert len({item.candidate_index for item in result.matches}) == 4
    assert not result.unmatched_candidate_indexes


def test_abstains_for_two_competing_candidates_even_when_one_is_clearly_observed():
    geometry, anchor, target = _scene()
    candidate = target.marker_candidate_pixels_px[0] + np.array([.15, .12])
    doubled = replace(target, marker_candidate_pixels_px=np.vstack((
        target.marker_candidate_pixels_px, candidate,
    )))
    result = _match(geometry, anchor, doubled)
    assert len(result.matches) == 4
    assert result.abstentions == (("dot-0", "competing_candidate_or_identity"),)
    assert result.unmatched_candidate_indexes == (0, 5)


def test_no_candidate_does_not_create_projected_positions():
    geometry, anchor, target = _scene()
    result = _match(geometry, anchor, replace(target, marker_candidate_pixels_px=np.empty((0, 2))))
    assert not result.matches
    assert result.abstentions == tuple(
        (marker, "no_candidate_within_gate") for marker in geometry.marker_ids
    )
    assert not result.unmatched_candidate_indexes


def test_guard_against_identity_labels_swapped_in_anchor():
    geometry, anchor, target = _scene()
    labels = dict(anchor.marker_pixels_px)
    labels["dot-0"], labels["dot-1"] = labels["dot-1"], labels["dot-0"]
    with pytest.raises(ValueError, match="labels do not uniquely agree"):
        _match(geometry, replace(anchor, marker_pixels_px=labels), target)


def test_rejects_a_repeated_board_image_or_previously_fitted_view_id():
    geometry, anchor, target = _scene()
    with pytest.raises(ValueError, match="must be distinct"):
        _match(geometry, anchor, replace(target, board_pixels_px=anchor.board_pixels_px))
    with pytest.raises(ValueError, match="must be distinct"):
        _match(geometry, anchor, replace(target, view_id=geometry.marker_quality[0].fit_view_ids[1]))


def test_rejects_unregistered_target_before_marker_matching():
    geometry, anchor, target = _scene()
    invalid_corners = target.board_pixels_px.copy()
    invalid_corners[0, 0] += 12
    with pytest.raises(ValueError, match="board pose exceeds"):
        _match(geometry, anchor, replace(target, board_pixels_px=invalid_corners))


def test_rejects_candidate_outside_calibrated_image():
    geometry, anchor, target = _scene()
    with pytest.raises(ValueError, match="outside the calibrated image"):
        _match(geometry, anchor, replace(target, marker_candidate_pixels_px=np.array([[640, 50]])))


def test_one_plausible_blob_cannot_claim_two_nearby_marker_ids():
    _, original_fit, original_validation = reference._case(5, depth=False)
    points = np.array([[11, 10, 0], [13, 10, 0], [75, 38, 0], [27, 56, 0], [42, 41, 0.0]])
    views = []
    for view, (rotation, translation) in zip(
        original_fit + original_validation, reference.POSES
    ):
        pixels, _ = reference.cv.projectPoints(
            points, np.array(rotation, dtype=float), np.array(translation, dtype=float),
            reference.CAMERA.camera_matrix, reference.CAMERA.distortion,
        )
        views.append(replace(
            view, marker_pixels_px=dict(zip(view.marker_pixels_px, map(tuple, pixels.reshape(-1, 2))))
        ))
    geometry = reference._solve(views[:4], views[4:])
    kwargs = (
        np.array([-.10, .18, .07]), np.array([-48., -53, 465]),
        reference.CAMERA.camera_matrix, reference.CAMERA.distortion,
    )
    corners, _ = reference.cv.projectPoints(reference.BOARD.object_points(), *kwargs)
    pixels, _ = reference.cv.projectPoints(points, *kwargs)
    xy = pixels.reshape(-1, 2)
    target = UnlabelledMarkerView(
        "independent target", reference.SIZE, corners.reshape(-1, 2),
        np.vstack((xy[:2].mean(axis=0), xy[2:])),
    )
    result = _match(geometry, views[0], target)
    assert result.abstentions == (
        ("dot-0", "competing_candidate_or_identity"),
        ("dot-1", "competing_candidate_or_identity"),
    )
    assert result.unmatched_candidate_indexes == (0,)
    assert len(result.matches) == 3
