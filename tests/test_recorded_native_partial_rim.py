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


def _retained():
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
        x_ball = 320 + (index - 6) * 55 if index > 6 else 320
        disk = np.hypot(x - x_ball, y - 240) < 25
        image = np.where(disk, 165 + index, 28).astype(np.uint8)
        if index == 6:
            image[215:267, 341:354] = 108
        for px in dots:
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


def test_local_native_review_never_writes_history_or_originals(local_review):  # noqa: F811
    _, path, call, _ = local_review
    stream, manifest, data = _retained()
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
    assert call("continuous-native-partial-rim-review", {
        **data, "observed_occlusion_xyxy": [1, 2, 650, 400],
    }).status_code == 422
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
