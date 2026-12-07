"""Reopen a saved synthetic NV12 clip and preserve the original shot result."""

import json
from hashlib import sha256
from io import BytesIO

import cv2 as cv
import numpy as np
import pytest
from test_real_shot_live_metric import _native_sample
from test_real_shot_live_metric_profile import _setup
from test_real_shot_metric_history import local_review  # noqa: F401

from openflight.camera.real_shot_live_metric_profile import prepare_live_metric_profile

# pylint: disable=no-member


def _retained(*, occluded=True, address_glare=False, partial_markers=False):
    manifest, club, setup = _setup()
    # Synthetic test scene, encoded in native layout; not a physical camera test.
    club["live_metric_setup"] = setup
    profile = prepare_live_metric_profile(manifest, club, setup)
    camera = profile.calibration.camera_matrix
    lens = profile.calibration.distortion
    rot = np.array([3.05, -.13, .12])
    shift = np.array([0., 0., 388.])
    dots = cv.projectPoints(
        np.asarray(profile.marker_xyz_mm), rot, shift, camera, lens,
    )[0].reshape(-1, 2)
    club["reference_px"] = dots.tolist()
    profile = prepare_live_metric_profile(manifest, club, setup)
    frames, chunks = [], []
    y, x = np.indices((480, 640))
    for index in range(9):
        travel = max(index - 6, 0) * 55
        x_ball, y_ball = (320 + travel, 240) if occluded else (320, 240 - travel)
        disk = np.hypot(x - x_ball, y - y_ball) < 25
        image = np.where(disk, 165 + index, 28).astype(np.uint8)
        if index == 5 and address_glare:
            image[231:250, 338:347] = 253
        if index == 6 and occluded:
            image[215:267, 341:354] = 108
        observed = dots
        if partial_markers and index in (5, 6, 7):
            offset = {5: -11, 6: -1, 7: 11}[index]
            observed = cv.projectPoints(
                np.asarray(profile.marker_xyz_mm), rot, shift + [offset, 0, 0], camera, lens,
            )[0].reshape(-1, 2)
            if index == 6:
                observed = observed[[0, 1, 3]]
        for px in observed:
            cv.circle(image, tuple(np.rint(px).astype(int)), 2, 245, -1)
        payload = image.tobytes() + bytes([128]) * (image.size // 2)
        digest = sha256(payload).hexdigest()
        frames.append({
            "index": index, "offset": index * len(payload), "size": len(payload), "sha256": digest,
            "driver_sample": {**_native_sample(201 + index), "python_received_sha256": digest},
        })
        chunks.append(payload)
    manifest.update(
        frames=frames, source="native_camera_diagnostic", state="complete",
        identity={**manifest["identity"], "backend": "media_foundation"},
        capture_purpose="automatic_shot_window",
        automatic_shot={
            "club_id": "retained-iron", "replay_calibration_revision": profile.revision,
            "replay_departure_bracket_indexes": [6, 7], "replay_confirmation_frame_index": 8,
            "detection_settings": {"threshold": 140, "minimum_area": 130, "marker_threshold": 210},
        },
    )
    data = {
        "id": manifest["id"], "club_profile": club, "club_id": "retained-iron",
        "target_frame_index": 6, "target_payload_sha256": frames[6]["sha256"],
        "observed_occlusion_xyxy": [341, 215, 354, 267], "confirmed_visible_occluder": True,
    }
    return BytesIO(b"".join(chunks)), manifest, data


def test_replay_reconstructs_qualified_native_partial_rim_from_original_saved_evidence():
    from openflight.camera.recorded_native_partial_rim import review_recorded_native_partial_rim

    stream, manifest, data = _retained()
    result = review_recorded_native_partial_rim(stream, manifest, data)
    assert result["status"] == "conditional_visible_rim_review"
    assert result["target_frame_index"] == 6
    assert result["target_payload_sha256"] == data["target_payload_sha256"]
    assert result["profile_revision"] == manifest["automatic_shot"]["replay_calibration_revision"]
    assert result["address_frame_indexes"] == (3, 4, 5)
    assert not result["archived"] and not result["physically_validated"]
    assert not result["sensor_contact_time_known"]
    assert result["review"]["candidate"]["angular_span_deg"] >= 210.


@pytest.mark.parametrize("operation", ("review", "compare_pose_paths", "earlier_opt_in", "compare_subpixel", "review_partial_markers"))
def test_local_native_review_never_writes_history_or_originals(local_review, operation):  # noqa: F811
    _, path, call, _ = local_review
    earlier = operation == "earlier_opt_in"
    stream, manifest, data = _retained(
        occluded=operation in ("review", "earlier_opt_in"),
        address_glare=earlier, partial_markers=operation == "review_partial_markers",
    )
    data["operation"] = "review" if earlier else operation
    if earlier:
        data["allow_earlier_address"] = True
    manifest["id"] = data["id"] = path.name
    manifest["schema"] = "openflight-continuous-v1"
    metadata = {key: value for key, value in manifest.items() if key != "frames"}
    payload, ledger = stream.getvalue(), "".join(json.dumps(row) + "\n" for row in manifest["frames"])
    (path / "recording.json").write_text(json.dumps(metadata), encoding="utf-8")
    (path / "frames.bin").write_bytes(payload)
    (path / "frames.jsonl").write_text(ledger, encoding="utf-8")
    (path / "result.json").write_text(
        json.dumps({"written": len(manifest["frames"]), "state": "complete"}), encoding="utf-8",
    )
    action = "continuous-native-partial-rim-review"
    assert call(action, data, desktop=False).status_code == 403
    response = call(action, data)
    assert response.status_code == 200, response.json
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json["archived"] is False
    assert call("continuous-metric-history").json["shots"] == []
    if operation in ("review", "earlier_opt_in"):
        assert response.json["address_frame_indexes"] == ([2, 3, 4] if earlier else [3, 4, 5])
        assert call(action, {**data, "observed_occlusion_xyxy": [1, 2, 650, 400]}).status_code == 422
    elif operation == "compare_subpixel":
        assert response.json["status"] == "conditional_subpixel_comparison"
        assert response.json["frame_indexes"] == [6, 7]
        assert set(response.json["comparison"]) == {"marker_pose", "ball_rim", "joint_pose_and_rim"}
        assert not response.json["physically_validated"] and not response.json["sensor_contact_time_known"]
        assert all(row["alternative"] is None and row["withheld_reason"]
                   for row in response.json["comparison"].values())
    elif operation == "review_partial_markers":
        assert response.json["status"] == "conditional_partial_marker_review"
        assert response.json["frame_indexes"] == [5, 6, 7]
        assert response.json["delivery_sequences"] == [206, 207, 208]
        assert len(set(response.json["original_luma_sha256"])) == 3
        assert len(response.json["observed_pixels_px"]) == len(response.json["conditional_marker_ids"]) == 3
        assert 0 < response.json["phase_sample_span"][0] < response.json["phase_sample_span"][1] < 1
        assert response.json["physically_validated"] is response.json["sensor_contact_time_known"] is False
        assert "impact" not in response.json
    else:
        assert response.json["status"] == "conditional_pose_path_comparison"
        assert response.json["frame_indexes"] == [5, 6, 7]
    assert (path / "frames.bin").read_bytes() == payload
    assert (path / "frames.jsonl").read_text(encoding="utf-8") == ledger


@pytest.mark.parametrize(("problem", "reason"), [
    ("unprepared", "same camera|calibration"),
    ("target_hash", "target frame hash"),
    ("imported", "complete native"),
    ("missing_receipt", "native payload receipt"),
    ("capture_changed", "SHA-256"),
    ("no_foreground", "independently visible"),
    ("changed_settings", "does not corroborate"),
])
def test_recorded_review_abstains_when_saved_evidence_no_longer_matches(problem, reason):
    from openflight.camera.recorded_native_partial_rim import review_recorded_native_partial_rim

    stream, manifest, data = _retained()
    if problem == "unprepared":
        manifest["automatic_shot"]["replay_calibration_revision"] = "0" * 64
    elif problem == "target_hash":
        data["target_payload_sha256"] = "0" * 64
    elif problem == "imported":
        manifest["source"] = "imported_original_recording"
    elif problem == "missing_receipt":
        del manifest["frames"][3]["driver_sample"]["python_received_sha256"]
    elif problem == "capture_changed":
        stream.seek(manifest["frames"][2]["offset"])
        stream.write(b"!")
    elif problem == "no_foreground":
        data["confirmed_visible_occluder"] = False
    elif problem == "changed_settings":
        manifest["automatic_shot"]["detection_settings"]["threshold"] = 253
    with pytest.raises(ValueError, match=reason):
        review_recorded_native_partial_rim(stream, manifest, data)


def test_recorded_foreground_proposal_uses_original_replay_without_confirming_a_mask():
    from openflight.camera.recorded_native_partial_rim import review_recorded_native_partial_rim

    stream, manifest, data = _retained()
    del data["confirmed_visible_occluder"], data["observed_occlusion_xyxy"]
    result = review_recorded_native_partial_rim(stream, manifest, {**data, "operation": "suggest_foreground"})
    assert result["status"] == "foreground_suggestion_only"
    assert result["suggestion"]["xyxy"] == (341, 215, 354, 267)
    assert result["suggestion"]["operator_confirmation_required"] is True
    assert result["physically_validated"] is result["archived"] is False
    assert "review" not in result
    with pytest.raises(ValueError, match="independently visible"):
        review_recorded_native_partial_rim(
            stream, manifest, {**data, "observed_occlusion_xyxy": list(result["suggestion"]["xyxy"])},
        )


@pytest.mark.parametrize("neighbor", ("prior", "following"))
def test_saved_pose_comparison_has_no_foreground_requirement_and_never_promotes_a_result(neighbor):
    from openflight.camera.recorded_native_partial_rim import review_recorded_native_partial_rim

    stream, manifest, data = _retained(occluded=False)
    data = {key: value for key, value in data.items() if key not in (
        "observed_occlusion_xyxy", "confirmed_visible_occluder",
    )}
    options = {"pose_neighbor": "following"} if neighbor == "following" else {}
    result = review_recorded_native_partial_rim(
        stream, manifest, {**data, "operation": "compare_pose_paths", **options},
    )
    assert result["status"] == "conditional_pose_path_comparison"
    indexes = (6, 7, 8) if neighbor == "following" else (5, 6, 7)
    assert result["frame_indexes"] == indexes
    assert result["delivery_sequences"] == tuple(201 + index for index in indexes)
    assert len(set(result["original_luma_sha256"])) == 3
    assert result["target_payload_sha256"] == data["target_payload_sha256"]
    assert result["comparison"]["physically_validated"] is False
    assert result["comparison"]["sensor_contact_time_known"] is False
    assert result["archived"] is result["physically_validated"] is False
    assert not result.get("impact") and "review" not in result

def test_recorded_optical_review_uses_an_earlier_linked_block_only_if_enabled():
    from openflight.camera.recorded_native_partial_rim import review_recorded_native_partial_rim

    stream, manifest, data = _retained(address_glare=True)
    with pytest.raises(ValueError, match="rim gap"):
        review_recorded_native_partial_rim(stream, manifest, data)
    result = review_recorded_native_partial_rim(stream, manifest, {**data, "allow_earlier_address": True})
    assert result["address_frame_indexes"] == (2, 3, 4)
    assert result["target_frame_index"] == 6 and not result["physically_validated"] and not result["archived"]
    with pytest.raises(ValueError, match="only supported"):
        review_recorded_native_partial_rim(stream, manifest, {**data, "allow_earlier_address": "true"})

def test_native_subpixel_models_share_the_baseline_but_can_withhold_independently():
    from test_live_subpixel_pose_review import _scene_with_fractional_lobes

    from openflight.camera.recorded_native_partial_rim import _subpixel_variants

    scene = _scene_with_fractional_lobes(False)
    variants = _subpixel_variants(*scene)
    pose, ball = variants["marker_pose"], variants["ball_rim"]
    assert pose["baseline"] == ball["baseline"] and pose["baseline"] is not None
    assert pose["alternative"] is not None and ball["alternative"] is not None
    density = ball["sampling_density"]
    assert density["physically_validated"] is False
    assert density["withheld_reason"] is None
    assert [row["frame_index"] for row in density["frames"]] == [8, 9]
    assert all(row["original_count"] >= 24 and row["center_delta_mm"] > 0
               for row in density["frames"])
    combined = variants["joint_pose_and_rim"]
    assert combined["baseline"] == pose["baseline"]
    assert combined["alternative"] is not None, combined["withheld_reason"]
    assert combined["alternative"] != pose["alternative"]
    assert combined["alternative"] != ball["alternative"]
    x, y = map(round, scene[3]["local_clubhead"]["frames"][1]["positions_px"][0])
    scene[1][1][1].image[y - 3:y + 4, x - 3:x + 4] = 26
    variants = _subpixel_variants(*scene)
    assert variants["marker_pose"]["alternative"] is None
    assert variants["marker_pose"]["withheld_reason"]
    assert variants["ball_rim"] == ball
    combined = variants["joint_pose_and_rim"]
    assert combined["alternative"] is None
    assert "Both independent" in combined["withheld_reason"]


def test_clipped_wing_comparison_requires_explicit_subpixel_scope():
    from openflight.camera.recorded_native_partial_rim import review_recorded_native_partial_rim

    stream, manifest, data = _retained(occluded=False)
    for operation, flag in (("compare_subpixel", "true"), ("suggest_foreground", True)):
        request = {**data, "operation": operation, "review_clipped_marker_wings": flag}
        with pytest.raises(ValueError, match="only supported"):
            review_recorded_native_partial_rim(stream, manifest, request)
    scoped = {**data, "operation": "compare_subpixel", "review_clipped_marker_wings": True}
    response = review_recorded_native_partial_rim(stream, manifest, scoped)
    clipped = response["comparison"]["clipped_marker_pose"]
    assert clipped["alternative"] is None and clipped["withheld_reason"]
    assert clipped["clipped_lobes_supported"] == 0 and not response["archived"]


def test_full_marker_frame_is_not_described_as_a_partial_pose():
    from openflight.camera.recorded_native_partial_rim import review_recorded_native_partial_rim

    stream, manifest, data = _retained(occluded=False)
    with pytest.raises(ValueError, match="already has four"):
        review_recorded_native_partial_rim(stream, manifest, {**data, "operation": "review_partial_markers"})


def test_saved_rim_stress_cannot_rescue_an_unqualified_baseline():
    from openflight.camera.recorded_native_partial_rim import review_recorded_native_partial_rim

    stream, manifest, data = _retained(occluded=False)
    initial = stream.getvalue()
    with pytest.raises(ValueError, match="optical ball center must be in front"):
        review_recorded_native_partial_rim(stream, manifest, {**data, "operation": "stress_ball_rim"})
    assert stream.getvalue() == initial
