"""Check 2D-to-3D live binding without promoting profile geometry to truth."""

import json

import pytest
from test_real_shot_contact_evidence_draft import _curved_draft, _draft

from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile


def _setup(curved=False):
    _, manifest, evidence = _curved_draft("wood") if curved else _draft()
    observations = evidence["annotations"][0]["marker_xy_px_by_id"]
    order = evidence["marker_ids_in_face_order"][::-1]
    club = {
        "club": "fixture",
        "camera_identity": manifest["identity"]["opened"],
        "mode": manifest["mode"],
        "calibration_json": evidence["optics_candidate_json"],
        "reference_px": [observations[name] for name in order],
    }
    setup = {
        "schema": "openflight-live-metric-setup-v1",
        "face_reference": evidence["face_reference"],
        "marker_ids_in_face_order": evidence["marker_ids_in_face_order"],
        "reference_marker_ids": order,
        "reference_confirmed": True,
        "marker_binding_source": "independent synthetic landmark identity",
        "ball_radius_mm": 21.3,
        "ball_radius_source": "known synthetic sphere",
    }
    return manifest, club, setup


@pytest.mark.parametrize("curved", (False, True))
def test_prepare_requires_a_correct_one_time_measured_correspondence(curved):
    manifest, club, setup = _setup(curved)
    profile = prepare_live_metric_profile(manifest, club, setup)
    assert profile.reference_fit_rms_px < 0.001
    assert profile.marker_ids == tuple(setup["reference_marker_ids"])
    assert profile.face.surface.value == ("curved" if curved else "planar")
    assert len(set(profile.marker_xyz_mm)) == (5 if curved else 4)
    assert profile.revision == prepare_live_metric_profile(manifest, club, setup).revision
    assert (
        profile.revision
        != prepare_live_metric_profile(
            manifest,
            club,
            {**setup, "ball_radius_mm": 21.31},
        ).revision
    )


@pytest.mark.parametrize(
    "change,error",
    [
        ({"reference_confirmed": False}, "Confirm the visible"),
        ({"reference_marker_ids": ["0", "0", "1", "3"]}, "distinct measured"),
        ({"reference_marker_ids": ["0", "2", "1", "3"]}, "pose"),
        ({"marker_binding_source": ""}, "marker_binding_source"),
        ({"ball_radius_source": ""}, "ball_radius_source"),
        ({"ball_radius_mm": None}, "positive"),
    ],
)
def test_prepare_refuses_missing_or_wrong_binding(change, error):
    manifest, club, setup = _setup()
    with pytest.raises(ValueError, match=error):
        prepare_live_metric_profile(manifest, club, {**setup, **change})


def test_prepare_refuses_stale_optics_camera_and_mode():
    manifest, club, setup = _setup()
    with pytest.raises(ValueError, match="same camera and exact native mode"):
        prepare_live_metric_profile({**manifest, "identity": {"opened": "other"}}, club, setup)
    optics = json.loads(club["calibration_json"])
    optics["mode"] = {**optics["mode"], "numerator": 120}
    with pytest.raises(ValueError, match="native mode"):
        prepare_live_metric_profile(
            manifest, {**club, "calibration_json": json.dumps(optics)}, setup
        )


@pytest.mark.parametrize("old_clip", (False, True))
def test_retained_replay_uses_only_original_calibration_revision(old_clip):
    from openflight.camera.real_shot_live_metric_profile import check_replay_calibration

    manifest, club, setup = _setup(curved=True)
    revision = prepare_live_metric_profile(manifest, club, setup).revision
    clip = {**manifest, "capture_purpose": "automatic_shot_window",
            "automatic_shot": {"club_id": "original-club",
                               "calibration_id" if old_clip else "replay_calibration_revision": revision}}
    candidate = {**club, "live_metric_setup": setup}
    assert check_replay_calibration(clip, "original-club", candidate) == {
        "revision": revision, "physically_validated": False,
    }
    with pytest.raises(ValueError, match="different club"):
        check_replay_calibration(clip, "other-club", candidate)
    with pytest.raises(ValueError, match="has changed"):
        check_replay_calibration(clip, "original-club", {
            **candidate, "live_metric_setup": {**setup, "ball_radius_mm": 21.31},
        })
    with pytest.raises(ValueError, match="does not identify"):
        check_replay_calibration({**clip, "automatic_shot": {}}, "original-club", candidate)



@pytest.mark.parametrize("curved", (False, True))
def test_hybrid_retains_the_independently_specified_surface(curved):
    manifest, club, setup = _setup(curved)
    with_hybrid = {**setup, "face_reference": {**setup["face_reference"], "family": "hybrid"}}
    profile = prepare_live_metric_profile(manifest, club, with_hybrid)
    assert profile.face.family.value == "hybrid"
    assert profile.face.surface.value == ("curved" if curved else "planar")
    assert (profile.face.bulge_radius_mm is not None) is curved



def test_calibration_receipt_serializes_exact_numeric_inputs_without_an_accuracy_claim():
    from openflight.camera.real_shot_live_metric_profile import calibration_receipt

    manifest, club, setup = _setup(curved=True)
    profile = prepare_live_metric_profile(manifest, club, setup)
    receipt = json.loads(json.dumps(calibration_receipt(profile), allow_nan=False))
    assert receipt["revision"] == profile.revision
    assert receipt["camera_matrix"] == profile.calibration.camera_matrix.tolist()
    assert receipt["distortion"] == profile.calibration.distortion.tolist()
    assert receipt["face"]["surface"] == "curved"
    assert receipt["ball_radius_mm"] == profile.ball_radius_mm
    assert len(receipt["reference_markers"]) == 5
    assert receipt["physically_validated"] is False


def _handed_setup(curved, side):
    manifest, club, setup = _setup(curved)
    geometry = setup["face_reference"]
    marker_field = "marker_xyz_mm" if curved else "marker_xy_mm"
    if side == "right":
        # Identical image observations in the solver's proper frame. A right-
        # handed club reports anatomical toe-positive X in the opposite direction.
        for name in (marker_field, "face_outline_xy_mm"):
            geometry[name] = [[-x, *rest] for x, *rest in geometry[name]]
    return manifest, club, {**setup, "face_handedness": side}


@pytest.mark.parametrize("curved", (False, True))
def test_right_club_semantic_axes_can_trigger_legacy_normal_rejection(curved):
    manifest, club, setup = _handed_setup(curved, "right")
    setup.pop("face_handedness")
    with pytest.raises(ValueError, match="satisfies the reprojection limit"):
        prepare_live_metric_profile(manifest, club, setup)


@pytest.mark.parametrize("side", ("left", "right"))
@pytest.mark.parametrize("curved", (False, True))
def test_explicit_handedness_can_fit_outward_normal_without_relaxing_pixel_limit(curved, side):
    from openflight.camera.real_shot_live_metric_profile import calibration_receipt

    manifest, club, setup = _handed_setup(curved, side)
    profile = prepare_live_metric_profile(manifest, club, setup)
    assert profile.reference_fit_rms_px < 0.001
    assert calibration_receipt(profile)["face_handedness"] == side
    assert calibration_receipt(profile)["physically_validated"] is False
    other = "left" if side == "right" else "right"
    with pytest.raises(ValueError, match="pose"):
        prepare_live_metric_profile(manifest, club, {**setup, "face_handedness": other})
    with pytest.raises(ValueError, match="handedness"):
        prepare_live_metric_profile(manifest, club, {**setup, "face_handedness": "auto"})


@pytest.mark.parametrize("curved", (False, True))
def test_reference_suggestion_recovers_shuffled_slots_without_confirmation(curved):
    from openflight.camera.real_shot_live_metric_profile import suggest_live_reference_binding

    manifest, club, setup = _handed_setup(curved, "right")
    cyclic = [*range(1, len(club["reference_px"])), 0]
    club["reference_px"] = [club["reference_px"][index] for index in cyclic]
    expected = [setup["reference_marker_ids"][index] for index in cyclic]
    draft = {**setup, "reference_marker_ids": [], "reference_confirmed": False}
    result = suggest_live_reference_binding(manifest, club, draft)
    assert result["reference_marker_ids"] == expected
    assert result["reference_fit_rms_px"] < 0.001
    assert result["physically_validated"] is False
    assert draft["reference_marker_ids"] == []
    with pytest.raises(ValueError, match="Confirm the visible"):
        prepare_live_metric_profile(manifest, club, draft)


def test_reference_suggestion_abstains_for_symmetric_pattern():
    import cv2 as cv
    import numpy as np
    from test_real_shot_pose_3d import ROTATION, TRANSLATION

    from openflight.camera.real_shot_live_metric_profile import suggest_live_reference_binding

    manifest, club, setup = _handed_setup(False, "left")
    square = [[-18, -18], [18, -18], [18, 18], [-18, 18]]
    setup["face_reference"]["marker_xy_mm"] = square
    optics = json.loads(club["calibration_json"])["optics"]
    club["reference_px"] = cv.projectPoints(  # pylint: disable=no-member
        np.column_stack([square, np.zeros(4)]).astype(float),
        cv.Rodrigues(ROTATION)[0], TRANSLATION,  # pylint: disable=no-member
        np.asarray(optics["camera_matrix"]), np.asarray(optics["distortion"]),
    )[0].reshape(-1, 2).tolist()
    with pytest.raises(ValueError, match="unique|ambiguous"):
        suggest_live_reference_binding(manifest, club, setup)


def test_uncompetitive_planar_pose_ambiguity_does_not_hide_unique_marker_order():
    from openflight.camera.real_shot_live_metric_profile import suggest_live_reference_binding

    manifest, club, setup = _handed_setup(False, "left")
    # A 180-degree permutation admits ambiguous poses.
    # The best of those poses is still more than 1 px worse than the true order.
    setup["face_reference"]["marker_xy_mm"] = [
        [-34.41213852, -18.62306721], [30.59696590, -17.41873713], [29.73991480, 16.46561894],
        [-34.00294407, 17.83212006], [-2.76768672, 0.85619630],
    ]
    club["reference_px"] = [
        [295.12997711, 261.40217702], [348.29309505, 259.55762286], [347.25793332, 231.56532265],
        [296.58369188, 232.22364172], [320.83997501, 245.12630961],
    ]
    setup.update(marker_ids_in_face_order=list("abcde"), reference_marker_ids=[], reference_confirmed=False)
    anchors = [{"reference_index": 4, "marker_id": "e"}]
    result = suggest_live_reference_binding(manifest, club, setup, reference_anchors=anchors)
    assert result["reference_marker_ids"] == list("abcde")
    assert result["reference_fit_rms_px"] < .26
    assert result["physically_validated"] is False


@pytest.mark.parametrize("ambiguous_rms", (.09, .12, .44))
def test_best_or_close_ambiguous_pose_still_vetoes_marker_suggestion(monkeypatch, ambiguous_rms):
    from types import SimpleNamespace

    from openflight.camera import real_shot_live_metric_profile as profile
    from openflight.camera.synthetic_face_landmark_pose import AmbiguousLandmarkPose

    manifest, club, setup = _handed_setup(True, "right")
    alternatives = iter((SimpleNamespace(rms_px=.10), ambiguous_rms))

    def solve(*_):
        result = next(alternatives, None)
        if result is None:
            raise ValueError("no pose within the reprojection limit")
        if isinstance(result, float):
            raise AmbiguousLandmarkPose("ambiguous nonplanar face pose", result)
        return result

    monkeypatch.setattr(profile, "_reference_pose", solve)
    with pytest.raises(ValueError, match="Marker identities are ambiguous"):
        profile.suggest_live_reference_binding(manifest, club, setup)


def _measured_planar_3d_profile(side):
    import cv2 as cv
    import numpy as np
    from test_real_shot_pose_3d import ROTATION, TRANSLATION

    from openflight.camera.real_shot_live_metric_profile import canonical_face_coordinates

    manifest, club, setup = _setup()
    optic = json.loads(club["calibration_json"])["optics"]
    geometry = setup["face_reference"]
    xy = geometry.pop("marker_xy_mm")
    geometry["marker_xyz_mm"] = [
        [(-x if side == "right" else x), y, z] for (x, y), z in zip(xy, (.3, 1.7, 2.8, .8), strict=True)
    ]
    pose_xy = canonical_face_coordinates(geometry["marker_xyz_mm"], side)
    pixels = cv.projectPoints(
        pose_xy,
        cv.Rodrigues(ROTATION)[0],
        TRANSLATION,
        np.asarray(optic["camera_matrix"]),
        np.asarray(optic["distortion"]),
    )[0].reshape(-1, 2)
    labels = setup["marker_ids_in_face_order"]
    club["reference_px"] = [pixels[labels.index(name)].tolist() for name in setup["reference_marker_ids"]]
    return manifest, club, {**setup, "face_handedness": side}


@pytest.mark.parametrize("side", ("left", "right"))
def test_planar_face_does_not_require_its_measured_markers_to_be_coplanar(side):
    from openflight.camera.real_shot_live_metric_profile import calibration_receipt

    manifest, club, setup = _measured_planar_3d_profile(side)
    profile = prepare_live_metric_profile(manifest, club, setup)
    assert profile.reference_fit_rms_px < 1e-5
    assert profile.face.surface.value == "planar"
    assert profile.face.bulge_radius_mm is None
    ids = setup["marker_ids_in_face_order"]
    expected = setup["face_reference"]["marker_xyz_mm"]
    assert dict(zip(profile.marker_ids, profile.marker_xyz_mm, strict=True)) == dict(zip(ids, map(tuple, expected), strict=True))
    assert calibration_receipt(profile)["physically_validated"] is False


@pytest.mark.parametrize("problem", ("nonfinite_depth", "mixed_coordinate_sets"))
def test_planar_3d_profile_refuses_incomplete_or_conflicting_geometry(problem):
    manifest, club, setup = _measured_planar_3d_profile("left")
    face = setup["face_reference"]
    if problem == "nonfinite_depth":
        face["marker_xyz_mm"][0][2] = float("nan")
        message = "finite measured 3D"
    else:
        face["marker_xy_mm"] = [point[:2] for point in face["marker_xyz_mm"]]
        message = "independently measured"
    with pytest.raises(ValueError, match=message):
        prepare_live_metric_profile(manifest, club, setup)
