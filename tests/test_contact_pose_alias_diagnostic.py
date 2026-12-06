"""Known symmetric landmark layouts show why pose agreement is not identity."""

from json import loads

import cv2 as cv
import numpy as np
import pytest
from test_real_shot_live_metric_profile import _setup
from test_real_shot_pose_3d import CAL, OPTIONS, ROTATION, TRANSLATION, _project

from openflight.camera.real_shot_live_metric_profile import suggest_live_reference_binding
from openflight.camera.real_shot_marker_profile import match_profile_window
from openflight.camera.real_shot_pose_3d import solve_bound_landmark_pose

# pylint: disable=no-member,protected-access

_MARKERS = np.array([[-40., -20., 0.], [40., -20., 0.], [40., 20., 0.], [-40., 20., 0.]])
_ALIAS = [2, 3, 0, 1]


def _observations():
    # The different steps are known inputs, not evenly spaced exposure assumptions.
    for angle, walk in ((-.02, -18), (0., 0), (.07, 27)):
        pose = ROTATION @ cv.Rodrigues(np.array([0., 0., angle]))[0]
        yield _project(_MARKERS, pose, TRANSLATION + np.array([walk, 0., 0.]))


def _fit(pixels):
    return solve_bound_landmark_pose(CAL, _MARKERS, pixels, **OPTIONS)


def _rotation_difference(a, b):
    relative = a.camera_from_face.rotation.T @ b.camera_from_face.rotation
    cos_angle = np.clip((np.trace(relative) - 1) / 2, -1, 1)
    return float(np.degrees(np.arccos(cos_angle)))


def test_separately_observed_third_pose_can_expose_inconsistent_symmetric_binding():
    observations = list(_observations())
    correct = list(map(_fit, observations))
    # Both contact endpoints are consistently mislabeled. A two-endpoint
    # smoothness check alone cannot distinguish the two solutions.
    competing = [_fit(row[_ALIAS]) for row in observations]
    assert all(fit.rms_px < 1e-6 for fit in correct + competing)
    assert all(not fit.physically_validated for fit in correct + competing)
    assert _rotation_difference(correct[1], correct[2]) < 5
    assert _rotation_difference(competing[1], competing[2]) < 5
    # The previous source has independent labels in this known synthetic case.
    assert _rotation_difference(correct[0], correct[1]) < 2
    assert _rotation_difference(correct[0], competing[1]) > 170
    # Without independent labels, flipping all three still looks smooth.
    assert _rotation_difference(competing[0], competing[1]) < 2


def test_production_association_retains_reference_order_but_cannot_validate_it():
    observations = list(_observations())
    frames = [
        {"index": i, "duplicate": False, "marker_candidates_px": row.tolist(),
         "marker_strong_candidates_px": row.tolist()}
        for i, row in enumerate(observations)
    ]
    for order in ([0, 1, 2, 3], _ALIAS):
        match = match_profile_window(
            frames, (1, 2), {"club": "generated symmetric", "reference_px": observations[0][order].tolist()},
        )
        assert match["anchor_index"] in (0, 1, 2)
        for actual, expected in zip(match["frames"], observations, strict=True):
            assert actual["status"] == "matched_full"
            assert all(actual["observed"])
            np.testing.assert_array_equal(actual["positions_px"], expected[order])


def test_reference_suggestion_requires_a_known_identity_for_indistinguishable_bindings():
    manifest, club, setup = _setup()
    club["reference_px"] = next(_observations()).tolist()
    setup["face_reference"]["marker_xy_mm"] = _MARKERS[:, :2].tolist()
    setup["face_handedness"] = "left"
    with pytest.raises(ValueError, match="unique|ambiguous"):
        suggest_live_reference_binding(manifest, club, setup)


def _symmetric_reference():
    manifest, club, setup = _setup()
    optics = loads(club["calibration_json"])["optics"]
    club["reference_px"] = cv.projectPoints(
        _MARKERS, cv.Rodrigues(ROTATION)[0], TRANSLATION,
        np.asarray(optics["camera_matrix"]), np.asarray(optics["distortion"]),
    )[0].reshape(-1, 2).tolist()
    setup["face_reference"]["marker_xy_mm"] = _MARKERS[:, :2].tolist()
    setup["face_handedness"] = "left"
    return manifest, club, setup


def test_known_physical_anchor_disambiguates_only_the_suggestion():
    from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile

    manifest, club, setup = _symmetric_reference()
    known = setup["marker_ids_in_face_order"]
    draft = {**setup, "reference_marker_ids": [], "reference_confirmed": False}
    anchors = [{"reference_index": 0, "marker_id": known[0]}]
    result = suggest_live_reference_binding(manifest, club, draft, reference_anchors=anchors)
    assert result["reference_marker_ids"] == known
    assert result["reference_fit_rms_px"] < .001
    assert result["physically_validated"] is False
    assert draft["reference_marker_ids"] == []
    with pytest.raises(ValueError, match="Confirm the visible"):
        prepare_live_metric_profile(manifest, club, {**draft, "reference_marker_ids": known})


@pytest.mark.parametrize("shape", ("wrong_index", "boolean", "unknown", "repeat_slot", "repeat_label", "extra", "null"))
def test_suggestion_rejects_malformed_or_duplicate_known_anchors(shape):
    manifest, club, setup = _symmetric_reference()
    a, b = setup["marker_ids_in_face_order"][:2]
    first = {"reference_index": 0, "marker_id": a}
    inputs = {
        "wrong_index": [{**first, "reference_index": 4}],
        "boolean": [{**first, "reference_index": False}],
        "unknown": [{**first, "marker_id": "unmeasured"}],
        "repeat_slot": [first, {**first, "marker_id": b}],
        "repeat_label": [first, {**first, "reference_index": 1}],
        "extra": [{**first, "evidence": "guessed"}],
        "null": None,
    }
    with pytest.raises(ValueError, match="anchor"):
        suggest_live_reference_binding(manifest, club, setup, reference_anchors=inputs[shape])


def test_geometrically_conflicting_anchors_do_not_generate_a_suggestion():
    manifest, club, setup = _symmetric_reference()
    labels = setup["marker_ids_in_face_order"]
    anchors = [{"reference_index": index, "marker_id": labels[name]} for index, name in ((0, 0), (1, 2))]
    with pytest.raises(ValueError, match="unique|ambiguous"):
        suggest_live_reference_binding(manifest, club, setup, reference_anchors=anchors)


def test_review_only_route_forwards_anchors_but_not_to_save(monkeypatch):
    from openflight.camera import continuous_recording_routes as routes

    manifest, club, setup = _symmetric_reference()
    metadata = {**manifest, "source": "synthetic_camera_setup_fixture"}
    monkeypatch.setattr(routes, "_recording_config", lambda _camera: (metadata, None, None))
    monkeypatch.setattr(routes, "_job", None)
    monkeypatch.setattr(routes, "_live", None)
    labels = setup["marker_ids_in_face_order"]
    draft = {**setup, "reference_marker_ids": [], "reference_confirmed": False}
    body = {"club_profile": club, "setup": draft,
            "reference_anchors": [{"reference_index": 0, "marker_id": labels[0]}]}
    result = routes._live_recording_action(
        "live-metric-profile-review", None, {**body, "suggest_reference_binding": True},
        physical_authorized=False,
    )
    assert result["reference_marker_ids"] == labels and result["physically_validated"] is False
    assert draft["reference_confirmed"] is False and not draft["reference_marker_ids"]
    with pytest.raises(ValueError, match="only used when suggesting"):
        routes._live_recording_action("live-metric-profile-review", None, body, physical_authorized=False)
