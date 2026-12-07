"""Engine integration on synthetic original bytes, not physical ground data."""

from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from json import dumps

import numpy as np
import pytest

from openflight.camera.continuous_recording import open_recording
from openflight.camera.ground_impact import GroundReference
from openflight.camera.ground_replay_evidence import GroundFrameOrigin, GroundReplayPose
from openflight.camera.recorded_ground_window import (
    read_ground_original_window,
    review_recorded_ground_replay,
)
from openflight.camera.rigid_frame import RigidFrameTransform

_WIDTH, _HEIGHT = 32, 24
_PIXELS = _WIDTH * _HEIGHT


def _fixture(*, duplicate_luma=False, duplicate_payload=False):
    mode = {"width": _WIDTH, "height": _HEIGHT, "pixel_format": "NV12",
            "numerator": 210, "denominator": 1, "format": 2}
    # Unique full payload is not enough: frame 1 in the repeat cases
    # has the same luminance as frame 0, before the selected interval.
    frames = [bytes([index]) * _PIXELS + bytes([128 + index]) * (_PIXELS // 2)
              for index in range(6)]
    if duplicate_luma:
        frames[1] = frames[0][:_PIXELS] + frames[1][_PIXELS:]
    if duplicate_payload:
        frames[1] = frames[0]
    entries = [
        {"index": i, "offset": i * len(payload), "size": len(payload),
         "sha256": sha256(payload).hexdigest(),
         "driver_sample": {"delivery_sequence": 901 + i, "discontinuity": False},
         "host_timestamp_ns": None}
        for i, payload in enumerate(frames)
    ]
    reference = GroundReference(
        np.zeros(3), np.array([0, 0, 1]), np.array([1, 0, 0]), np.array([0, 0, 21]), 1.0,
    )
    sole = np.array([[0, -2, 0], [0, 2, 0], [3, 0, 3]])
    poses = tuple(GroundReplayPose(
        GroundFrameOrigin(
            "test-nv12", i, 901 + i, sha256(frames[i]).hexdigest(),
            sha256(frames[i][:_PIXELS]).hexdigest(), None,
        ),
        RigidFrameTransform(np.eye(3), np.array([x, 0, z])),
    ) for i, (x, z) in enumerate([(-15, 5), (-5, -5), (5, -10), (15, 10)], start=1))
    return BytesIO(b"".join(frames)), {
        "id": "test-nv12", "state": "complete", "mode": mode, "frames": entries
    }, {"reference": reference, "sole_vertices_mm": sole, "poses": poses}


def test_original_window_and_independent_poses_produce_separate_model_outcomes(tmp_path):
    stream, manifest, supplied = _fixture()
    recordings = manifest.pop("frames")
    (tmp_path / "recording.json").write_text(dumps({
        **manifest, "schema": "openflight-continuous-v1",
    }), encoding="utf-8")
    (tmp_path / "result.json").write_text(dumps({
        "state": "complete", "written": len(recordings),
    }), encoding="utf-8")
    (tmp_path / "frames.bin").write_bytes(stream.getvalue())
    (tmp_path / "frames.jsonl").write_text(
        "".join(f"{dumps(entry)}\n" for entry in recordings), encoding="utf-8",
    )
    manifest = open_recording(tmp_path)
    with (tmp_path / "frames.bin").open("rb") as original:
        assert read_ground_original_window(original, manifest, 1, 4) == tuple(
            pose.origin for pose in supplied["poses"]
        )
        result = review_recorded_ground_replay(original, manifest, (1, 4), **supplied)
    assert result.first_contact.status == "estimated"
    assert result.first_contact.frame_bracket == (1, 2)
    assert result.first_contact.ball_relative_mm == pytest.approx(-10)
    assert result.low_point.status == "sampled"
    assert result.low_point.sample_frame == 3
    assert result.low_point.ball_relative_mm == pytest.approx(5)


@pytest.mark.parametrize("repeat_type", ("duplicate_luma", "duplicate_payload"))
def test_detects_repeat_origin_before_window_even_with_original_delivery(repeat_type):
    stream, manifest, supplied = _fixture(**{repeat_type: True})
    origins = read_ground_original_window(stream, manifest, 1, 4)
    assert origins[0].duplicate_of_index == 0
    assert origins[0].delivery_sequence == 902
    assert (manifest["frames"][0]["sha256"] == origins[0].payload_sha256) == (
        repeat_type == "duplicate_payload"
    )
    result = review_recorded_ground_replay(stream, manifest, (1, 4), **supplied)
    assert result.first_contact.reason == result.low_point.reason == "repeated_frame_evidence"


def test_rejects_recovered_recording_and_corrupt_frame_outside_review_window():
    stream, manifest, _ = _fixture()
    with pytest.raises(ValueError, match="completed"):
        read_ground_original_window(stream, {**manifest, "state": "partial"}, 1, 4)
    stream.seek(manifest["frames"][-1]["offset"])
    stream.write(b"changed")
    with pytest.raises(ValueError, match="failed SHA-256"):
        read_ground_original_window(stream, manifest, 1, 4)


@pytest.mark.parametrize(("sample", "message"), (
    (None, "interrupted"), ({"delivery_sequence": 903}, "interrupted"),
    ({"delivery_sequence": 903, "discontinuity": True}, "interrupted"),
    ({"delivery_sequence": True, "discontinuity": False}, "sequence"),
    ({"delivery_sequence": None, "discontinuity": False}, "sequence"),
    ({"delivery_sequence": 903, "discontinuity": False, "python_received_sha256": "incorrect"},
     "receipt hashes"),
))
def test_requires_driver_evidence_not_host_timestamps(sample, message):
    stream, manifest, _ = _fixture()
    item = manifest["frames"][2]
    item["driver_sample"] = sample
    item["host_timestamp_ns"] = 900_000_000
    with pytest.raises(ValueError, match=message):
        read_ground_original_window(stream, manifest, 1, 4)


def test_refuses_delivery_gap_or_alternative_pose_without_interpolation():
    stream, manifest, supplied = _fixture()
    sample = manifest["frames"][2]["driver_sample"]
    old = sample["delivery_sequence"]
    sample["delivery_sequence"] += 1
    result = review_recorded_ground_replay(stream, manifest, (1, 4), **supplied)
    assert result.first_contact.reason == result.low_point.reason == "nonconsecutive_delivery_evidence"
    sample["delivery_sequence"] = old
    first, *rest = supplied["poses"]
    supplied["poses"] = (replace(first, origin=replace(first.origin, luminance_sha256="b" * 64)), *rest)
    result = review_recorded_ground_replay(stream, manifest, (1, 4), **supplied)
    assert result.first_contact.reason == result.low_point.reason == "pose_original_frame_mismatch"


def test_known_break_before_first_selected_frame_does_not_cross_review_window():
    stream, manifest, supplied = _fixture()
    # Media Foundation marks a break immediately before this sample, not
    # after it. Only indices 1–4 feed the pose reconstruction.
    manifest["frames"][1]["driver_sample"]["discontinuity"] = True
    manifest["frames"][0]["driver_sample"]["delivery_sequence"] = 880
    result = review_recorded_ground_replay(stream, manifest, (1, 4), **supplied)
    assert result.first_contact.status == "estimated"
    assert result.first_contact.frame_bracket == (1, 2)
    assert result.first_contact.ball_relative_mm == pytest.approx(-10)
    assert result.low_point.status == "sampled"
    assert result.low_point.sample_frame == 3


def test_window_start_still_requires_a_known_discontinuity_flag():
    stream, manifest, _ = _fixture()
    del manifest["frames"][1]["driver_sample"]["discontinuity"]
    with pytest.raises(ValueError, match="interrupted"):
        read_ground_original_window(stream, manifest, 1, 4)
