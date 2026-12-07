"""Reproject real synthetic landmarks while leaving hidden positions unavailable."""

import cv2 as cv
import numpy as np
import pytest
from test_partial_native_pose_review import _scene
from test_real_shot_pose_3d import ROTATION, TRANSLATION

from openflight.camera.native_perspective_marker_review import (
    _verified_matches,
    review_unlabelled_middle_markers,
)
from openflight.camera.real_shot_live_metric_profile import canonical_face_coordinates

# pylint: disable=no-member,protected-access


@pytest.mark.parametrize("curved", (False, True))
def test_three_unlabelled_pixels_survive_perspective_and_no_missing_coordinate_is_invented(curved):
    profile, records, views, _, _ = _scene(curved)
    recognized = [(i, xy) for i, xy in enumerate(views[1]["positions_px"]) if xy is not None]
    candidates = [[22., 32.], *[xy for _, xy in reversed(recognized)], [590., 330.]]
    result = review_unlabelled_middle_markers(profile, records, (views[0], views[2]), candidates)
    assert result.frame_indexes == (24, 25, 26)
    assert len(set(result.original_luma_sha256)) == 3
    assert result.conditional_marker_ids == tuple(profile.marker_ids[i] for i, _ in recognized)
    assert result.observed_pixels_px == tuple(tuple(xy) for _, xy in recognized)
    assert all(value < .15 for value in result.independent_holdout_errors_px)
    assert result.phase_sample_span[0] <= .37 <= result.phase_sample_span[1]
    assert not result.physically_validated and not result.sensor_contact_time_known


@pytest.mark.parametrize("defect", ("gap", "duplicate_candidates", "clutter", "missing"))
def test_unsupported_middle_frame_withholds_instead_of_joining_competing_dots(defect):
    profile, records, views, _, _ = _scene(True)
    candidates = [list(xy) for xy in views[1]["positions_px"] if xy is not None]
    if defect == "gap":
        records[2][1].driver_sample["delivery_sequence"] += 1
        reason = "consecutive"
    elif defect == "duplicate_candidates":
        candidates[2] = candidates[0]
        reason = "distinct"
    elif defect == "clutter":
        candidates.append([candidates[1][0], candidates[1][1] + .1])
        reason = "unique association"
    else:
        candidates[2] = [400., 400.]
        reason = "unique association"
    with pytest.raises(ValueError, match=reason):
        review_unlabelled_middle_markers(profile, records, (views[0], views[2]), np.asarray(candidates))


def test_three_dot_phase_is_not_unique_when_five_clutter_dots_fit_another_phase():
    profile, records, views, travel, angle = _scene(True)
    three = [xy for xy in views[1]["positions_px"] if xy is not None]
    phase = .70
    alternative = cv.projectPoints(
        canonical_face_coordinates(profile.marker_xyz_mm, profile.face_handedness),
        cv.Rodrigues(ROTATION @ cv.Rodrigues(phase * angle)[0])[0],
        TRANSLATION + phase * travel,
        profile.calibration.camera_matrix,
        profile.calibration.distortion,
    )[0].reshape(-1, 2)
    for position in alternative:
        cv.circle(records[1][1].image, tuple(np.rint(position).astype(int)), 2, 195, -1)
    with pytest.raises(ValueError, match="competing"):
        review_unlabelled_middle_markers(
            profile, records, (views[0], views[2]), np.vstack((three, alternative)),
        )


def test_one_blob_cannot_support_multiple_alternative_marker_ids():
    distances = np.full((5, 5, 4), 10.)
    distances[1, [0, 1, 2], [0, 1, 2]] = .2
    distances[3, [0, 1, 2, 3, 4], 3] = .2
    assert _verified_matches(distances) == ((0, 0), (1, 1), (2, 2))
