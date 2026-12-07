"""Exercise guided impact review with independently known synthetic geometry."""

import io
import json
from hashlib import sha256

import cv2 as cv
import numpy as np
import pytest
from test_real_shot_contact_geometry import _fixture as synthetic_geometry

from openflight.camera.real_shot_contact_evidence_draft import review_recorded_contact_draft

# pylint: disable=no-member
_RECORDING = "abcd" * 8


def _draft(*, repeated_luma=False):
    manifest, geometry = synthetic_geometry()
    mode = {
        **manifest["mode"],
        "numerator": 210,
        "denominator": 1,
        "format": 2,
        "pixel_format": "NV12",
    }
    bound = geometry["bound_image_evidence"]
    candidate = {
        **bound["optics_candidate"],
        "mode": mode,
        "recording_id": "synthetic-optics",
        "board": {"columns": 7, "rows": 5, "square_size_mm": 20},
    }
    manifest.update(id=_RECORDING, mode=mode, source="synthetic_camera_setup_fixture", frames=[])
    pixels, observations = [], []
    offset = 0
    for index, endpoint in enumerate(bound["endpoints"]):
        image = np.full((mode["height"], mode["width"]), 40, np.uint8)
        rim = endpoint["silhouette_rim_px"]
        cv.fillConvexPoly(image, np.rint(rim).astype(np.int32), 130)
        for marker in endpoint["markers"]:
            cv.circle(image, tuple(np.rint(marker["xy_px"]).astype(int)), 2, 248, -1)
        luma = pixels[0][: image.size] if repeated_luma and pixels else image.tobytes()
        payload = luma + bytes([127 + index]) * (image.size // 2)
        pixels.append(payload)
        digest = sha256(payload).hexdigest()
        observations.append(
            {
                "source": "operator_manual_visual_annotation",
                "index": index,
                "frame_sha256": digest,
                "marker_xy_px_by_id": {
                    observation["id"]: observation["xy_px"] for observation in endpoint["markers"]
                },
                "rim_xy_px": rim,
            }
        )
        manifest["frames"].append(
            {"index": index, "sha256": digest, "offset": offset, "size": len(payload)}
        )
        offset += len(payload)
    data = {
        "id": _RECORDING,
        "optics_candidate_json": json.dumps(candidate),
        "calibration_id": "synthetic-planar",
        "face_reference": {
            "surface": "planar",
            "model_id": "synthetic-plane",
            "evidence_source": "known synthetic face",
            "marker_xy_mm": [row[:2] for row in bound["measured_marker_xyz_mm"].values()],
            "face_outline_xy_mm": geometry["outline_xy_mm"],
        },
        "marker_ids_in_face_order": list(bound["measured_marker_xyz_mm"]),
        "marker_binding_source": "synthetic marker IDs",
        "departure_confirmed": True,
        "annotations": observations,
        "ball_radius_mm": geometry["ball_radius_mm"],
        "ball_radius_source": "known synthetic sphere",
        "phase_hypotheses": bound["phase_hypotheses"],
        "phase_model_evidence": bound["phase_model_evidence"],
        "tangency_tolerance_mm": geometry["tangency_tolerance_mm"],
        "max_spread_mm": geometry["max_spread_mm"],
    }
    return io.BytesIO(b"".join(pixels)), manifest, data


def _estimate(result):
    assert (
        not result["archived"]
        and not result["physically_validated"]
        and not result["sensor_contact_time_known"]
    )
    assert result["status"] == "calibrated_input_estimate"
    assert result["evidence_source"] == "operator_manual_visual_annotation"
    assert result["impact"]["x_mm"] == pytest.approx(9, abs=1e-4)
    assert result["impact"]["y_mm"] == pytest.approx(6, abs=1e-4)
    assert result["impact"]["x_bounds_mm"] == pytest.approx([8.6, 9.4], abs=1e-4)


def test_draft_builds_a_bounded_estimate_from_two_hash_bound_original_images():
    frames, manifest, data = _draft()
    # A calibrated profile can have five physical dots even if the fifth is not observed.
    data["marker_ids_in_face_order"].append("extra")
    data["face_reference"]["marker_xy_mm"].append([0, 21])
    result = review_recorded_contact_draft(frames, manifest, data)
    _estimate(result)
    assert result["frame_sha256"] == [row["frame_sha256"] for row in data["annotations"]]
    assert (
        result["optics_candidate_file_sha256"]
        == sha256(data["optics_candidate_json"].encode()).hexdigest()
    )


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("index", 3, "adjacent"),
        ("index", True, "adjacent"),
        ("frame_sha256", "wrong", "frame hashes"),
        ("source", "roi_candidate", "manual observations"),
        ("rim_xy_px", [[1, 2]] * 7, "8–128"),
        ("rim_xy_px", [[1, 2]] * 8, "distinct"),
        ("rim_xy_px", [[float("nan"), 2]] * 8, "original raster"),
        ("marker_xy_px_by_id", {"0": [3, 4], "1": [4, 5], "2": [5, 6]}, "4–5"),
        (
            "marker_xy_px_by_id",
            {"0": [3, 4], "1": [4, 5], "2": [5, 6], "3": [640, 7]},
            "original raster",
        ),
        (
            "marker_xy_px_by_id",
            {"0": [3, 4], "1": [4, 5], "2": [5, 6], "unknown": [6, 7]},
            "measured identity",
        ),
    ],
)
def test_draft_rejects_unbound_or_insufficient_observations(field, value, message):
    frames, manifest, data = _draft()
    data["annotations"][1][field] = value
    with pytest.raises(ValueError, match=message):
        review_recorded_contact_draft(frames, manifest, data)


@pytest.mark.parametrize(
    "mutation,message",
    [
        ({"recording_id": _RECORDING}, "separate optics candidate"),
        ({"camera_identity": "different"}, "same camera"),
        ({"mode": {"width": 320}}, "native mode"),
        ({"optics": {"fit_rms_px": 0, "held_out_rms_px": [0.1, 0.1, 1.2]}}, "held-out"),
    ],
)
def test_draft_rejects_incompatible_optics(mutation, message):
    frames, manifest, data = _draft()
    data["optics_candidate_json"] = json.dumps(
        {**json.loads(data["optics_candidate_json"]), **mutation}
    )
    with pytest.raises(ValueError, match=message):
        review_recorded_contact_draft(frames, manifest, data)


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("history_profile", {"session_id": "cannot-save"}, "non-saving"),
        ("departure_confirmed", False, "Confirm the last stationary"),
        ("phase_hypotheses", [0.5, 0.5, 0.5], "phase hypotheses"),
        ("phase_model_evidence", " ", "phase_model_evidence"),
        ("ball_radius_source", "", "ball_radius_source"),
        ("ball_radius_mm", True, "finite and positive"),
        ("face_reference", {"surface": "curved"}, "matching the measured planar or curved face"),
        (
            "face_reference",
            {"surface": "planar", "evidence_class": "studio_candidate"},
            "face-local planar",
        ),
    ],
)
def test_draft_rejects_missing_evidence_or_non_review_input(field, value, message):
    frames, manifest, data = _draft()
    data[field] = value
    with pytest.raises(ValueError, match=message):
        review_recorded_contact_draft(frames, manifest, data)


def test_draft_rechecks_frame_bytes_and_rejects_duplicate_luma_even_if_chroma_changed():
    frames, manifest, data = _draft(repeated_luma=True)
    with pytest.raises(ValueError, match="identical luminance"):
        review_recorded_contact_draft(frames, manifest, data)
    frames.seek(0)
    frames.write(b"broken")
    with pytest.raises(ValueError, match="failed SHA-256"):
        review_recorded_contact_draft(frames, manifest, data)


@pytest.mark.parametrize("tolerance", (0.1, 1.0))
def test_one_pixel_sensitivity_uses_real_contact_solver_without_changing_nominal(tolerance):
    frames, manifest, data = _draft()
    data["tangency_tolerance_mm"] = tolerance
    baseline = review_recorded_contact_draft(frames, manifest, data)
    assert "pixel_sensitivity" not in baseline
    stress = review_recorded_contact_draft(frames, manifest, {**data, "check_pixel_sensitivity": True})
    result = stress.pop("pixel_sensitivity")
    assert stress == baseline
    assert result["step_px"] == 1
    assert not result["physically_validated"]
    marker = result["groups"]["single_marker_shift"]
    rim = result["groups"]["ball_rim_translation"]
    radial = result["groups"]["ball_rim_radial"]
    assert 0 <= radial["supported"] <= radial["attempted"] == 4
    assert (radial["max_shift_mm"] is None) == (radial["supported"] == 0)
    assert marker["attempted"] == 32
    assert 0 < rim["supported"] <= rim["attempted"] == 8
    if tolerance == 0.1:
        assert marker["supported"] == 0
        assert marker["max_shift_mm"] is None
    else:
        assert 0 < marker["supported"] < 32
        assert marker["max_shift_mm"] > 0
    assert rim["max_shift_mm"] > 0
    repeated = review_recorded_contact_draft(
        frames, manifest, {**data, "check_pixel_sensitivity": True}
    )
    assert repeated["pixel_sensitivity"] == result


def test_draft_withholds_mm_when_supported_phases_exceed_spread_limit():
    frames, manifest, data = _draft()
    data["check_pixel_sensitivity"] = True
    data["max_spread_mm"] = 0.3
    result = review_recorded_contact_draft(frames, manifest, data)
    assert result["status"] == "insufficient_contact_evidence"
    assert result["impact"] is None
    assert "pixel_sensitivity" not in result
    assert not result["archived"]


def test_guided_contact_review_uses_local_route_and_never_writes_archive(tmp_path, monkeypatch):
    from openflight import server
    from openflight.camera import continuous_recording_routes as routes

    frames, manifest, data = _draft()
    archive = tmp_path / "sessions.sqlite3"
    recording = archive.with_suffix(".recordings") / _RECORDING
    recording.mkdir(parents=True)
    (recording / "recording.json").write_text(
        json.dumps({**manifest, "schema": "openflight-continuous-v1"})
    )
    (recording / "frames.bin").write_bytes(frames.getvalue())
    (recording / "frames.jsonl").write_text(
        "".join(json.dumps(entry) + "\n" for entry in manifest["frames"])
    )
    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(routes, "_producer_sha", lambda: "a" * 40)
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", archive)
    client = server.app.test_client()
    route = "/api/face-impact/camera-setup/continuous-impact-draft-review"
    assert client.post(route, json=data).status_code == 403
    response = client.post(route, json=data, headers={"X-OpenFlight-Camera-Setup": "1"})
    assert response.status_code == 200, response.get_data(as_text=True)
    _estimate(response.json)
    assert response.json["analysis_sha"] == "a" * 40
    assert not archive.exists()


def _curved_draft(family, *, hide_fifth=False):
    from test_real_shot_metric_sensitivity import _scene

    manifest, curved = _scene(True, rotate_delta=np.deg2rad(4), ball_step_mm=8.0)
    manifest["mode"].update(numerator=210, denominator=1, format=2)
    _, _, data = _draft()
    optics = curved["bound_image_evidence"]["optics_candidate"]
    candidate = {
        **optics,
        "recording_id": "separate-curved-optics",
        "board": {"columns": 7, "rows": 5, "square_size_mm": 20},
    }
    evidence = curved["bound_image_evidence"]
    markers = evidence["measured_marker_xyz_mm"]
    data.update(
        optics_candidate_json=json.dumps(candidate),
        face_reference={
            "surface": "curved",
            "family": family,
            "model_id": "synthetic-curved",
            "evidence_source": "independent two-radius virtual surface",
            "marker_xyz_mm": list(markers.values()),
            "face_outline_xy_mm": [[-42, -24], [42, -24], [42, 24], [-42, 24]],
            "bulge_radius_mm": 270.0,
            "roll_radius_mm": 240.0,
        },
        marker_ids_in_face_order=list(markers),
        annotations=[],
        ball_radius_mm=curved["ball_radius_mm"],
        phase_hypotheses=evidence["phase_hypotheses"],
        tangency_tolerance_mm=0.25,
        max_spread_mm=1.5,
    )
    mode = manifest["mode"]
    manifest.update(id=_RECORDING, frames=[])
    data["id"] = _RECORDING
    raw = io.BytesIO()
    for index, endpoint in enumerate(evidence["endpoints"]):
        rim = endpoint["silhouette_rim_px"]
        observed = endpoint["markers"][:4] if hide_fifth and index == 1 else endpoint["markers"]
        image = np.full((mode["height"], mode["width"]), 40, np.uint8)
        cv.fillConvexPoly(image, np.rint(rim).astype(np.int32), 130)
        for marker in observed:
            cv.circle(image, tuple(np.rint(marker["xy_px"]).astype(int)), 2, 248, -1)
        bytes_nv12 = image.tobytes() + bytes([128]) * (image.size // 2)
        digest = sha256(bytes_nv12).hexdigest()
        manifest["frames"].append(
            {
                "index": index,
                "offset": raw.tell(),
                "size": len(bytes_nv12),
                "sha256": digest,
            }
        )
        raw.write(bytes_nv12)
        data["annotations"].append(
            {
                "source": "operator_manual_visual_annotation",
                "index": index,
                "frame_sha256": digest,
                "marker_xy_px_by_id": {p["id"]: p["xy_px"] for p in observed},
                "rim_xy_px": rim,
            }
        )
    return raw, manifest, data


@pytest.mark.parametrize("family,hide_fifth", [("driver", False), ("wood", True), ("hybrid", False)])
def test_guided_curved_draft_uses_measured_xyz_and_radii(family, hide_fifth):
    frames, manifest, data = _curved_draft(family, hide_fifth=hide_fifth)
    result = review_recorded_contact_draft(frames, manifest, data)
    assert result["status"] == "calibrated_input_estimate"
    assert result["impact"]["x_mm"] == pytest.approx(12, abs=1e-3)
    assert result["impact"]["y_mm"] == pytest.approx(-9, abs=1e-3)
    assert not result["archived"] and not result["physically_validated"]


@pytest.mark.parametrize(
    "change,message",
    [
        ({"bulge_radius_mm": None}, "bulge_radius_mm"),
        ({"roll_radius_mm": 0}, "roll_radius_mm"),
        ({"bulge_radius_mm": 30}, "radii do not cover"),
        ({"marker_xyz_mm": [[-41, -21], [40, -20], [39, 21], [-36, 20]]}, "3D points"),
        ({"family": "iron"}, "matching the measured planar or curved face"),
    ],
)
def test_guided_curved_draft_does_not_infer_missing_or_incompatible_geometry(change, message):
    frames, manifest, data = _curved_draft("driver")
    data["face_reference"].update(change)
    with pytest.raises(ValueError, match=message):
        review_recorded_contact_draft(frames, manifest, data)


def test_guided_marker_holdout_with_four_dots_does_not_remove_an_observation():
    frames, manifest, data = _draft()
    baseline = review_recorded_contact_draft(frames, manifest, data)
    data["check_marker_holdout"] = True
    compared = review_recorded_contact_draft(frames, manifest, data)
    report = compared.pop("marker_holdout")
    assert compared == baseline
    assert report["frames"] == [
        {"frame_index": i, "attempted": 0, "supported": 0, "max_shift_mm": None}
        for i in (0, 1)
    ]
    assert report["physically_validated"] is False


def test_guided_marker_holdout_changes_only_the_diagnostic_with_five_observed_markers():
    frames, manifest, data = _draft()
    baseline = review_recorded_contact_draft(frames, manifest, data)
    pts = np.column_stack((data["face_reference"]["marker_xy_mm"], np.zeros(4)))
    camera = np.array(json.loads(data["optics_candidate_json"])["optics"]["camera_matrix"])
    fifth = np.array([[8., 14., 0.]])
    for row in data["annotations"]:
        ok, rotation, translation = cv.solvePnP(pts, np.array(list(row["marker_xy_px_by_id"].values())),
                                                camera, None)
        assert ok
        new = cv.projectPoints(fifth, rotation, translation, camera, None)[0].ravel()
        row["marker_xy_px_by_id"]["fifth"] = new.tolist()
    data["face_reference"]["marker_xy_mm"].append(fifth[0, :2].tolist())
    data["marker_ids_in_face_order"].append("fifth")
    fitted = review_recorded_contact_draft(frames, manifest, data)
    data["check_marker_holdout"] = True
    compared = review_recorded_contact_draft(frames, manifest, data)
    holdout = compared.pop("marker_holdout")
    assert fitted == compared
    assert fitted["impact"]["x_mm"] == pytest.approx(baseline["impact"]["x_mm"], abs=1e-4)
    for index, row in enumerate(holdout["frames"]):
        assert row["frame_index"] == index
        assert row["attempted"] == row["supported"] == 5
        assert row["max_shift_mm"] < 1e-4


@pytest.mark.parametrize("family", ("iron", "wood"))
def test_coupled_sensitivity_is_an_opt_in_comparison_not_a_changed_estimate(family):
    frames, manifest, data = _draft() if family == "iron" else _curved_draft(family)
    nominal = review_recorded_contact_draft(frames, manifest, data)
    assert nominal["impact"] is not None
    reviewed = review_recorded_contact_draft(
        frames, manifest, {**data, "check_coupled_sensitivity": True},
    )
    evidence = reviewed.pop("coupled_pixel_sensitivity")
    assert nominal == reviewed
    assert not evidence["physically_validated"] and evidence["step_px"] == 1
    assert evidence["method"] == "two_endpoint_coupled_pixel_stress"
    assert sum(group["attempted"] for group in evidence["groups"].values()) == 14
    assert sum(group["supported"] for group in evidence["groups"].values()) > 0
    assert all(0 <= group["supported"] <= group["attempted"] for group in evidence["groups"].values())
    assert evidence == review_recorded_contact_draft(
        frames, manifest, {**data, "check_coupled_sensitivity": True},
    )["coupled_pixel_sensitivity"]
    print(f"{family}: {evidence['groups']}")
