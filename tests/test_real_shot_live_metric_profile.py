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
