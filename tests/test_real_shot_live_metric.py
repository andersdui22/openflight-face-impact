"""Feed actual live contact math and raw optical evidence on generated images."""

from hashlib import sha256
from types import SimpleNamespace

import cv2 as cv
import numpy as np
import pytest
from test_real_shot_live_metric_profile import _setup
from test_real_shot_pose_3d import ROTATION, TRANSLATION

from openflight.camera.live_shot_recording import LiveShotRecording, _attach_live_estimate
from openflight.camera.offline_session_archive import OfflineSessionArchive
from openflight.camera.real_shot_live_metric import estimate_live_metric
from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile
from openflight.camera.real_shot_marker_profile import GEOMETRIC_REACQUISITION
from openflight.camera.real_shot_metric_analytics import metric_archive_analytics
from openflight.camera.real_shot_metric_history import recent_live_outcomes
from openflight.camera.real_shot_tracking import _shot_ball

# pylint: disable=no-member,protected-access


def _scene(curved, distortion=None, fast=False, profile=None):
    if profile is None:
        profile = prepare_live_metric_profile(*_setup(curved))
    x, y = (0.0, 5.0) if fast else (12.0, -9.0)
    if curved:
        rx, ry = profile.face.bulge_radius_mm, profile.face.roll_radius_mm
        qx, qy = np.sqrt(rx**2 - x**2), np.sqrt(ry**2 - y**2)
        point = np.array([x, y, qx - rx + qy - ry])
        normal = np.array([x / qx, y / qy, 1.0])
        normal /= np.linalg.norm(normal)
    else:
        point = np.array([x, y, 0.0])
        normal = np.array([0.0, 0.0, 1.0])
    radius = profile.ball_radius_mm
    globe = ROTATION @ (point + radius * normal) + TRANSLATION
    camera = profile.calibration.camera_matrix
    lens = profile.calibration.distortion
    rows, optical_tracks, matches = [], [], []
    for index, phase in [(8, -1), (9, 1)]:
        shift = float(phase if distortion != "no_crossing" else phase / 2 - 2)
        t = TRANSLATION + ROTATION @ np.array(
            [shift * (14 if fast else 4), 0.0, shift * (8 if fast else 3)]
        )
        center = globe + ROTATION @ np.array([phase * (12 if fast else 2.0), 0.0, 0.0])
        axis = center / np.linalg.norm(center)
        right = np.cross([0, 1, 0], axis)
        right /= np.linalg.norm(right)
        down = np.cross(axis, right)
        arc = np.linspace(0, 2 * np.pi, 96, endpoint=False)
        half = np.arcsin(radius / np.linalg.norm(center))
        rays = np.cos(half) * axis + np.sin(half) * (
            np.cos(arc)[:, None] * right + np.sin(arc)[:, None] * down
        )
        rim = cv.projectPoints(rays, np.zeros(3), np.zeros(3), camera, lens)[0].reshape(-1, 2)
        pose = cv.Rodrigues(ROTATION)[0]
        landmarks = cv.projectPoints(
            np.asarray(profile.marker_xyz_mm, dtype=float),
            pose,
            t,
            camera,
            lens,
        )[0].reshape(-1, 2)
        image = np.full((480, 640), 26, np.uint8)
        cv.fillConvexPoly(image, np.rint(rim).astype(np.int32), 195)
        seen = len(landmarks)
        if index == 9 and ((curved and not fast) or distortion == "missing"):
            seen -= 1
        for landmark in landmarks[:seen]:
            cv.circle(image, tuple(np.rint(landmark).astype(int)), 2, 245, -1)
        if distortion == "blur" and index == 9:
            image = cv.GaussianBlur(image, (45, 9), 15, 2)
        ball, source = _shot_ball(image, 100, 160)
        optical_tracks.append(
            {"index": index, "ball": ball, "ball_source": source, "duplicate": False}
        )
        rows.append((index, SimpleNamespace(image=image), False))
        matches.append(
            {
                "index": index,
                "marker_evidence": ["observed"] * seen + ["estimated"] * (len(landmarks) - seen),
                "observed": [True] * seen + [False] * (len(landmarks) - seen),
                "positions_px": landmarks.tolist(),
            }
        )
    shot = {
        "departure_bracket_indexes": [8, 9],
        "lock_frame_index": 5,
        "ball_lock_radius_px": optical_tracks[0]["ball"]["radius"],
        "local_clubhead": {"frames": matches},
    }
    return profile, rows, {"frames": optical_tracks}, shot


@pytest.mark.parametrize("curved", (False, True))
def test_automatic_live_contact_uses_raw_optical_rim_and_measured_front_face(curved):
    result = estimate_live_metric(*_scene(curved))
    assert result["status"] == "calibrated_input_estimate"
    assert result["impact"]["x_mm"] == pytest.approx(12, abs=2.0)
    assert result["impact"]["y_mm"] == pytest.approx(-9, abs=2.0)
    assert not result["physically_validated"]
    assert not result["sensor_contact_time_known"]
    fits = result["fit_diagnostics"]
    assert fits["schema"] == "openflight-live-face-fit-diagnostics-v1"
    assert [row["frame_index"] for row in fits["endpoints"]] == [8, 9]
    for row in fits["endpoints"]:
        assert row["strong_observed_dots"] >= 4
        assert row["pose_method"] == ("nonplanar_ap3p_lm" if curved else "planar_ippe")
        assert 0 <= row["pose_rms_px"] <= 1.5
        assert row["optical_rim_samples"] > 4
        assert row["optical_rim_threshold_shift_px"] >= 0
        assert 0 <= row["sphere_max_residual_rad"] <= 0.003


def test_live_contact_with_raised_markers_still_uses_a_planar_face():
    from test_real_shot_live_metric_profile import _measured_planar_3d_profile

    profile = prepare_live_metric_profile(*_measured_planar_3d_profile("left"))
    result = estimate_live_metric(*_scene(False, profile=profile))
    assert result["impact"]["x_mm"] == pytest.approx(12, abs=2.0)
    assert result["impact"]["y_mm"] == pytest.approx(-9, abs=2.0)
    assert all(
        endpoint["pose_method"] == "nonplanar_ap3p_lm" for endpoint in result["fit_diagnostics"]["endpoints"]
    )
    assert result["physically_validated"] is False


@pytest.mark.parametrize(
    "distortion,error",
    [
        ("blur", "boundary|elongated|circular|radius|directly localized"),
        ("missing", "strong observed dots"),
        ("no_crossing", "unique approaching"),
    ],
)
def test_automatic_live_estimator_abstains_instead_of_filling_missing_geometry(distortion, error):
    with pytest.raises(ValueError, match=error):
        estimate_live_metric(*_scene(False, distortion))


def test_independent_marker_reacquisition_alone_does_not_support_metric_interpolation():
    profile, observations, report, shot = _scene(False)
    shot["local_clubhead"]["frames"][1]["candidate_policy"] = GEOMETRIC_REACQUISITION
    with pytest.raises(ValueError, match="continuous contact pose"):
        estimate_live_metric(profile, observations, report, shot)


@pytest.mark.parametrize("curved", (False, True))
@pytest.mark.parametrize("dim", (False, True))
@pytest.mark.parametrize("source", ("fixture", "native", "native_missing"))
def test_production_worker_detects_and_archives_a_conditional_live_result(tmp_path, curved, dim, source):
    profile, frames, _, _ = _scene(curved, fast=True)
    pre, post = (item[1].image for item in frames)
    if dim:
        pre[pre == 195] = 116
        post[post == 195] = 116
    archive = OfflineSessionArchive(tmp_path / "session.sqlite3")
    recorder = LiveShotRecording(
        {
            "requested_fps": 30,
            "mode": {"width": 640, "height": 480},
            "camera_session_id": "generated-session",
            "source": "synthetic_camera_setup_fixture" if source == "fixture" else "native_camera_diagnostic",
            "identity": {"backend": "fixture" if source == "fixture" else "media_foundation"},
            "app_sha": "synthetic",
            "player_id": "generated-player",
            "club_id": "generated-club",
            "calibration_id": None,
        },
        640 * 480 * 3 // 2,
        capture_window={"pre_frames": 7, "post_frames": 3},
        observation={
            "threshold": 205 if dim else 100,
            "minimum_area": 160,
            "marker_threshold": 210,
            "metric_profile": profile,
            "club_profile": {"club": "fixture", "reference_px": profile.reference_xy_px},
        },
        save_result=lambda evidence, provenance: archive.save(
            evidence, provenance, kind="real_live"
        ),
    )
    try:
        for index in range(15):
            raster = pre.copy() if index <= 8 else np.roll(post, 20 * (index - 9), axis=1)
            raster[0, 0] = 4 + index
            sample = _native_sample(index + 201) if source == "native" else None
            recorder._observe(index, SimpleNamespace(image=raster, driver_sample=sample))
        recorder.stop()
        assert recorder.finished.wait(2)
        assert recorder.confirmed_count == 1
        trace = archive.recent_shots("real_live")[0]["provenance"]["tracking_trace"]
        assert all(row["host_arrival_ns"] is None for row in trace["frames"])
        assert trace["sensor_exposure_timing_verified"] is False
        [saved] = archive.recent_shots("real_live")
        result = saved["evidence"]
        assert result["departure_bracket_indexes"] == [8, 9]
        contact_evidence = result["contact_evidence"]
        [history] = recent_live_outcomes(archive, 0)["shots"]
        assert history["contact_evidence"] == contact_evidence
        if source == "native_missing":
            assert result["measurement_status"] == "withheld"
            assert "uninterrupted Media Foundation delivery evidence" in result["failure_reason"]
            assert result["measurement_blockers"] == ["unsupported_live_contact_evidence"]
            stationary = contact_evidence["stationary_address_optical_review"]
            assert stationary["status"] == "withheld"
            assert "Media Foundation delivery" in stationary["reason"]
            assert result["x_mm"] is None
            assert "live_metric" not in result
            return
        assert history["live_metric"]["fit_diagnostics"] == result["live_metric"]["fit_diagnostics"]
        endpoints = result["live_metric"]["fit_diagnostics"]["endpoints"]
        if source == "native":
            assert [row["native_delivery_sequence"] for row in endpoints] == [209, 210]
        else:
            assert all("native_delivery_sequence" not in row for row in endpoints)
        assert contact_evidence["metric_profile_ready"]
        for index, row in zip((8, 9), contact_evidence["endpoints"], strict=True):
            assert row["frame_index"] == index
            assert row["frame_state"] == "distinct_original"
            assert row["ball_localization"] == ("dim_ir" if dim else "configured")
            assert row["marker_evidence"]["strong_observed"] >= 4
            assert sum(row["marker_evidence"].values()) == len(profile.marker_ids)
        assert result["measurement_status"] == "calibrated_input_estimate", result["failure_reason"]
        assert result["live_metric"]["impact"]["x_mm"] == pytest.approx(0, abs=2)
        assert not result["physically_validated"]
        assert not saved["provenance"]["native_media_retained"]
        assert len(set(saved["provenance"]["original_luma_sha256"])) == 2
        if dim:
            assert result["live_metric"]["ball_localization_sources"] == ["dim_ir", "dim_ir"]
            assert result["live_metric"]["address_rim_frame_index"] < 8
            address_digest = saved["provenance"]["address_rim_luma_sha256"]
            assert address_digest not in saved["provenance"]["original_luma_sha256"]
            assert len(address_digest) == 64
        else:
            assert "address_rim_luma_sha256" not in saved["provenance"]

        summary = metric_archive_analytics(archive)
        assert summary["counts"]["eligible_estimates"] == 1
        assert summary["physical_statistics"] is None
        heatmap = summary["estimate_groups"][0]["heatmap"]["counts_low_to_high_y"]
        assert sum(map(sum, heatmap)) == 1
        assert archive.exclude_false_live_registration(result["session_id"], result["shot_id"])
        assert metric_archive_analytics(archive)["counts"]["eligible_estimates"] == 0
    finally:
        recorder.stop()
        recorder.finished.wait(2)


def _low_light_scene(curved):
    profile, observations, report, shot = _scene(curved)
    for (_, frame, _), row in zip(observations, report["frames"]):
        frame.image[frame.image == 195] = 116
        row["ball"], row["ball_source"] = _shot_ball(frame.image, 205, 160)
        assert row["ball_source"] == "dim_ir"
    address = observations[0][1].image.copy()
    address[0, 0] += 1
    ball, source = _shot_ball(address, 205, 160)
    assert source == "dim_ir"
    lock = shot["lock_frame_index"]
    observations.insert(0, (lock, SimpleNamespace(image=address), False))
    report["frames"].insert(
        0, {"index": lock, "ball": ball, "ball_source": source, "duplicate": False}
    )
    return profile, observations, report, shot


@pytest.mark.parametrize("curved", (False, True))
def test_low_light_localization_uses_independently_reviewed_raw_address_and_endpoint_rims(curved):
    result = estimate_live_metric(*_low_light_scene(curved))
    assert result["status"] == "calibrated_input_estimate"
    assert result["impact"]["x_mm"] == pytest.approx(12, abs=2)
    assert result["impact"]["y_mm"] == pytest.approx(-9, abs=2)
    assert result["address_rim_frame_index"] == 5
    assert result["ball_localization_sources"] == ["dim_ir", "dim_ir"]
    assert result["physically_validated"] is False
    assert result["sensor_contact_time_known"] is False


def _alternative_address_scene(case):
    profile, observations, report, shot = _low_light_scene(False)
    lock, stable, departure = observations
    lock[1].image[lock[1].image == 116] = 37
    stable_row = report["frames"][1]
    alternatives, alternative_rows = [], []
    for index in (6, 7):
        image = stable[1].image.copy()
        image[0, 0] += 7 if case == "repeated" else index
        if case in ("valid", "motion", "endpoint", "single"):
            image[image == 116] += index - 6
        ball = stable_row["ball"].copy()
        if case == "motion" and index == 6:
            ball["x"] += 4
        if case != "single" or index == 7:
            alternatives.append((index, SimpleNamespace(image=image), False))
            alternative_rows.append({**stable_row, "index": index, "ball": ball})
    if case == "endpoint":
        departure[1].image[departure[1].image == 116] = 37
    observations[1:1] = alternatives
    report["frames"][1:1] = alternative_rows
    return profile, observations, report, shot


def test_two_consistent_address_rims_can_replace_a_failed_initial_radius_check():
    result = estimate_live_metric(*_alternative_address_scene("valid"))
    assert result["address_rim_frame_index"] == 7
    assert result["address_rim_support_frame_indexes"] == [6, 7]
    assert result["departure_bracket_indexes"] == [8, 9]
    assert result["impact"]["x_mm"] == pytest.approx(12, abs=2)
    assert result["physically_validated"] is False
    assert result["sensor_contact_time_known"] is False


def test_alternate_radius_records_both_original_support_hashes_without_replacing_endpoint_hashes():
    profile, observations, report, shot = _alternative_address_scene("valid")
    evidence = {"departure_bracket_indexes": [8, 9]}
    provenance = {}
    _attach_live_estimate(evidence, provenance, profile, (observations, report, shot))
    digests = {index: sha256(frame.image).hexdigest() for index, frame, _ in observations}
    assert provenance["address_rim_support_luma_sha256"] == [digests[6], digests[7]]
    assert provenance["original_luma_sha256"] == [digests[8], digests[9]]


@pytest.mark.parametrize("case", ("single", "repeated", "repeated_rim", "motion", "endpoint"))
def test_alternate_radius_requires_independent_stationary_rims_and_unchanged_endpoint_gates(case):
    with pytest.raises(ValueError, match="contrast"):
        estimate_live_metric(*_alternative_address_scene(case))


@pytest.mark.parametrize(
    ("bad_evidence", "reason"),
    [
        ("missing_address", "independent raw address"),
        ("repeat_address_luma", "independent raw address"),
        ("different_address", "independently locked address"),
        ("address_specular_plateau", "clipped plateau"),
        ("endpoint_low_contrast", "contrast"),
        ("endpoint_ambiguous", "directly localized"),
    ],
)
def test_low_light_branch_does_not_promote_weak_or_repeated_optical_evidence(bad_evidence, reason):
    profile, observations, report, shot = _low_light_scene(False)
    address = observations[0][1]
    if bad_evidence == "missing_address":
        observations.pop(0)
    elif bad_evidence == "repeat_address_luma":
        address.image = observations[1][1].image.copy()
    elif bad_evidence == "different_address":
        report["frames"][0]["ball"]["x"] += 50
    elif bad_evidence == "address_specular_plateau":
        address.image[address.image == 116] = 255
    elif bad_evidence == "endpoint_low_contrast":
        departure = observations[-1][1]
        departure.image[departure.image == 116] = 37
    else:
        report["frames"][-1]["ball_source"] = "ambiguous"
    with pytest.raises(ValueError, match=reason):
        estimate_live_metric(profile, observations, report, shot)


@pytest.mark.parametrize("curved", (False, True))
def test_right_club_keeps_toe_positive_in_live_archive_and_sensitivity_bounds(curved):
    from test_real_shot_live_metric_profile import _handed_setup

    legacy, observations, report, shot = _scene(curved)
    expected = estimate_live_metric(legacy, observations, report, shot)
    right = prepare_live_metric_profile(*_handed_setup(curved, "right"))
    result = estimate_live_metric(right, observations, report, shot)
    assert result["impact"]["x_mm"] == pytest.approx(-expected["impact"]["x_mm"])
    assert result["impact"]["x_mm"] < 0
    assert result["impact"]["x_bounds_mm"] == pytest.approx(
        [-value for value in reversed(expected["impact"]["x_bounds_mm"])]
    )
    for key in ("y_mm", "radial_mm", "xyz_camera_mm"):
        assert result["impact"][key] == pytest.approx(expected["impact"][key])
    assert result["outline_xy_mm"] == [[-x, y] for x, y in expected["outline_xy_mm"]]
    assert not result["physically_validated"]


def _native_sample(sequence, **updates):
    return {
        "provenance": "media_foundation_stream_sample", "delivery_sequence": sequence,
        "discontinuity": False, **updates,
    }


@pytest.mark.parametrize(("left", "right", "error"), [
    (_native_sample(101), _native_sample(103), "consecutive"),
    (_native_sample(101), _native_sample(101), "consecutive"),
    (_native_sample(101), _native_sample(100), "consecutive"),
    (None, None, "uninterrupted"),
    (None, _native_sample(102), "uninterrupted"),
    (_native_sample(101), _native_sample(102, discontinuity=True), "uninterrupted"),
    (_native_sample(101), _native_sample(102, discontinuity=None), "uninterrupted"),
    (_native_sample(101), _native_sample(102, provenance="fixture"), "uninterrupted"),
    (_native_sample(101), _native_sample(True), "known"),
    (_native_sample(101), _native_sample(None, sample_time_100ns=102), "known"),
])
def test_native_metric_withholds_when_an_endpoint_lacks_adjacent_delivery(left, right, error):
    profile, observations, report, shot = _scene(False)
    samples = dict(zip(shot["departure_bracket_indexes"], (left, right), strict=True))
    for index, frame, _ in observations:
        frame.driver_sample = samples.get(index)
    with pytest.raises(ValueError, match=error):
        estimate_live_metric(profile, observations, report, shot, native_media_foundation=True)


def test_native_metric_retains_delivery_only_even_without_timestamps():
    profile, observations, report, shot = _scene(False)
    for index, frame, _ in observations:
        frame.driver_sample = _native_sample(index + 201)
    result = estimate_live_metric(profile, observations, report, shot, native_media_foundation=True)
    assert [row["native_delivery_sequence"] for row in result["fit_diagnostics"]["endpoints"]] == [209, 210]
    assert result["sensor_contact_time_known"] is False
    assert result["physically_validated"] is False


def _native_alternate_address_scene(case):
    profile, observations, report, shot = _alternative_address_scene("valid")
    for index, frame, _ in observations:
        sequence = index + 201 + (1 if index >= 8 and case == "gap" else 0)
        frame.driver_sample = _native_sample(
            sequence, discontinuity=(index == 7 and case == "discontinuity"),
        )
        if index == 6 and case == "missing":
            frame.driver_sample = None
    return profile, observations, report, shot


def test_native_alternate_radius_accepts_verified_consecutive_address_support():
    result = estimate_live_metric(
        *_native_alternate_address_scene("valid"), native_media_foundation=True,
    )
    assert result["address_rim_support_frame_indexes"] == [6, 7]
    assert result["physically_validated"] is False
    assert result["sensor_contact_time_known"] is False


@pytest.mark.parametrize("case", ("gap", "discontinuity", "missing"))
def test_native_alternate_radius_does_not_cross_missing_delivery_evidence(case):
    with pytest.raises(ValueError, match="continued native delivery"):
        estimate_live_metric(
            *_native_alternate_address_scene(case), native_media_foundation=True,
        )


def test_distinct_native_delivery_indexes_cannot_make_reused_endpoint_pixels_a_contact():
    profile, observations, report, shot = _scene(False)
    first, last = (row[1] for row in observations)
    last.image = first.image.copy()
    first.driver_sample = _native_sample(208)
    last.driver_sample = _native_sample(209)
    report["frames"][1]["ball"] = report["frames"][0]["ball"].copy()
    with pytest.raises(ValueError, match="Departure endpoint luminance is byte-identical"):
        estimate_live_metric(profile, observations, report, shot, native_media_foundation=True)


def test_alternate_radius_cannot_reuse_first_departed_pixels_as_stationary_support():
    profile, observations, report, shot = _native_alternate_address_scene("valid")
    # Earlier frames 6 and 7 differ, but the latter raw raster reoccurs at
    # the purported departure endpoint. Distinct indices are not proof.
    observations[-1][1].image = observations[2][1].image.copy()
    report["frames"][-1]["ball"] = report["frames"][2]["ball"].copy()
    with pytest.raises(ValueError, match="contrast"):
        estimate_live_metric(profile, observations, report, shot, native_media_foundation=True)


def _native_single_address_scene(case):
    profile, observations, report, shot = _low_light_scene(False)
    initial, stable, departure = observations
    for index in (6, 7):
        pixels = stable[1].image.copy()
        pixels[0, 0] += index
        if case == "pair_fallback":
            pixels[pixels == 116] += index - 6
        if case != "missing" or index != 6:
            observations.insert(index - 5, (index, SimpleNamespace(image=pixels), False))
    for index, frame, _ in observations:
        gap = int(case == "gap" and index >= 6)
        frame.driver_sample = _native_sample(index + 201 + gap, discontinuity=(case == "discontinuity" and index == 6))
    if case == "duplicate":
        index, frame, _ = observations[1]
        observations[1] = (index, frame, True)
    if case == "pair_fallback":
        # The old lock cannot cross the interruption, but a new supported pair can.
        initial[1].driver_sample = _native_sample(201)
        first_address = report["frames"][1]
        report["frames"][1:1] = [{**first_address, "index": index} for index in (6, 7)]
    assert stable[0] == 8 and departure[0] == 9
    return profile, observations, report, shot


@pytest.mark.parametrize("case", ("gap", "discontinuity", "missing", "duplicate"))
def test_native_initial_optical_radius_needs_continuous_delivery(case):
    with pytest.raises(ValueError, match="continued native delivery"):
        estimate_live_metric(*_native_single_address_scene(case), native_media_foundation=True)


@pytest.mark.parametrize(("case", "indexes"), (("valid", [5]), ("pair_fallback", [6, 7])))
def test_native_optical_radius_uses_only_uninterrupted_address_support(case, indexes):
    result = estimate_live_metric(*_native_single_address_scene(case), native_media_foundation=True)
    support = result.get("address_rim_support_frame_indexes", [result["address_rim_frame_index"]])
    assert support == indexes
    assert result["departure_bracket_indexes"] == [8, 9]
    assert result["sensor_contact_time_known"] is False
    assert result["physically_validated"] is False
