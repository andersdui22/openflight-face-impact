"""A missing-marker pose review with explicit phase and native provenance."""

from types import SimpleNamespace

import cv2 as cv
import numpy as np
import pytest
from test_real_shot_live_metric import _native_sample
from test_real_shot_live_metric_profile import _setup
from test_real_shot_pose_3d import ROTATION, TRANSLATION

from openflight.camera.partial_native_pose_review import review_partial_native_pose
from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile

# pylint: disable=no-member,protected-access


def _scene(curved, path="normal"):
    profile = prepare_live_metric_profile(*_setup(curved))
    model = np.asarray(profile.marker_xyz_mm, dtype=float)
    translation_delta = np.array([45., 6., -19.])
    rotation_delta = np.array([.08, -.04, .1])
    if path == "stationary":
        translation_delta *= 0.
        rotation_delta *= 0.
    records, tracks = [], []
    for index, phase in [(24, 0.), (25, .37), (26, 1.)]:
        rotation = ROTATION @ cv.Rodrigues(phase * rotation_delta)[0]
        translation = TRANSLATION + phase * translation_delta
        pixels = cv.projectPoints(
            model, cv.Rodrigues(rotation)[0], translation,
            profile.calibration.camera_matrix, profile.calibration.distortion,
        )[0].reshape(-1, 2)
        visible = 3 if index == 25 else len(model)
        indexes = [0, 1, len(model) - 1] if visible == 3 else list(range(visible))
        image = np.full((480, 640), 26, np.uint8)
        image[0, 0] = index
        positions = [position.tolist() if i in indexes else None for i, position in enumerate(pixels)]
        for position in pixels[indexes]:
            cv.circle(image, tuple(np.rint(position).astype(int)), 2, 195, -1)
        records.append((index, SimpleNamespace(image=image, driver_sample=_native_sample(index + 300)), False))
        tracks.append({
            "index": index,
            "marker_evidence": ["observed" if i in indexes else "missing" for i in range(len(model))],
            "observed": [i in indexes for i in range(len(model))],
            "positions_px": positions,
        })
    return profile, records, tracks, translation_delta, rotation_delta


@pytest.mark.parametrize("curved", (False, True))
def test_three_observed_dots_check_a_pose_without_inventing_a_fourth(curved):
    profile, records, tracks, travel, angle = _scene(curved)
    result = review_partial_native_pose(profile, records, tracks)
    assert result.frame_indexes == (24, 25, 26)
    assert result.delivery_sequences == (324, 325, 326)
    assert len(set(result.original_luma_sha256)) == 3
    assert result.observed_middle_ids == tuple(profile.marker_ids[i] for i in (0, 1, len(profile.marker_ids) - 1))
    assert result.phase_fraction == pytest.approx(.37, abs=.011)
    assert result.phase_sample_span[0] <= .37 <= result.phase_sample_span[1]
    assert len(result.leave_one_out_errors_px) == 3
    assert max(result.leave_one_out_errors_px) < .15
    np.testing.assert_allclose(result.interpolated_pose.rotation, ROTATION @ cv.Rodrigues(.37 * angle)[0], atol=.002)
    np.testing.assert_allclose(result.interpolated_pose.translation_mm, TRANSLATION + .37 * travel, atol=.5)
    assert result.sensor_contact_time_known is False
    assert result.physically_validated is False


@pytest.mark.parametrize("problem,reason", [
    ("gap", "consecutive"),
    ("duplicate", "distinct"),
    ("weak", "strong"),
    ("stationary", "constrain"),
    ("conflict", "support|held-out"),
])
def test_rejects_bad_delivery_and_uncheckable_phase(problem, reason):
    profile, records, tracks, _, _ = _scene(False, path=problem)
    if problem == "gap":
        records[2][1].driver_sample = _native_sample(327)
    elif problem == "duplicate":
        records[1][1].image = records[0][1].image.copy()
    elif problem == "weak":
        tracks[1]["marker_evidence"][0] = "weak"
    elif problem == "conflict":
        tracks[1]["positions_px"][0][1] += 11.
    with pytest.raises(ValueError, match=reason):
        review_partial_native_pose(profile, records, tracks)


@pytest.mark.parametrize("defect", ["endpoint_only_three", "reacquired", "discontinuous", "collinear"])
def test_middle_frame_review_does_not_replace_mandatory_evidence(defect):
    from openflight.camera.real_shot_marker_profile import GEOMETRIC_REACQUISITION

    profile, records, tracks, _, _ = _scene(False)
    if defect == "endpoint_only_three":
        tracks[0]["marker_evidence"][0] = "missing"
        expected = "four"
    elif defect == "reacquired":
        tracks[1]["candidate_policy"] = GEOMETRIC_REACQUISITION
        expected = "reacquisition"
    elif defect == "discontinuous":
        records[1][1].driver_sample = _native_sample(325, discontinuity=True)
        expected = "uninterrupted"
    else:
        for index, seen in enumerate(tracks[1]["observed"]):
            if seen:
                tracks[1]["positions_px"][index][1] = 240.
        expected = "noncollinear"
    with pytest.raises(ValueError, match=expected):
        review_partial_native_pose(profile, records, tracks)


def test_driver_and_host_timestamps_do_not_determine_the_interpolated_pose():
    profile, records, tracks, _, _ = _scene(False)
    original = review_partial_native_pose(profile, records, tracks)
    for k, (_, frame, _) in enumerate(records):
        frame.host_timestamp_ns = (5 - k) * 2**40
        frame.driver_sample["sample_time_100ns"] = 0
    alternative = review_partial_native_pose(profile, records, tracks)
    assert original.phase_fraction == alternative.phase_fraction == pytest.approx(.37)
    assert original.phase_sample_span == alternative.phase_sample_span
