"""Hardware-free tests for the diagnostic recording writer and local replay API."""

import io
import json
from hashlib import sha256
from threading import Event
from time import monotonic, sleep
from zipfile import ZipFile

import numpy as np
import pytest
from test_real_shot_metric_history import local_review  # noqa: F401

from openflight.camera import continuous_recording as storage
from openflight.camera.triggered_buffer import CameraFrame


def _frame(index=0):
    payload = bytes([index]) * 12
    return CameraFrame(
        image=np.zeros((2, 4), dtype=np.uint8), sensor_timestamp_ns=100 + index,
        host_timestamp_ns=100 + index, exposure_us=0, analogue_gain=0,
        driver_sample={"delivery_sequence": index, "sample_time_100ns": 500 + index,
                       "python_received_sha256": sha256(payload).hexdigest()},
        native_payload=payload,
    )


def _writer(root):
    return storage.ContinuousRecording(root, {"mode": {"pixel_format": "NV12"}}, 5, 0, 12, 210)


def test_native_bytes_and_recover_indexed_prefix(tmp_path):
    writer = _writer(tmp_path)
    for index in range(10):
        writer.offer(_frame(index))
    writer.stop()
    assert writer.finished.wait(2)
    manifest = storage.open_recording(writer.path)
    assert manifest["state"] == "complete"
    assert writer.status()["rejected"] == 0
    with (writer.path / "frames.bin").open("rb") as stream:
        for index, entry in enumerate(manifest["frames"]):
            assert entry["driver_sample"]["delivery_sequence"] == index
            assert storage.read_payload(stream, entry) == _frame(index).native_payload
    (writer.path / "result.json").unlink()
    with (writer.path / "frames.bin").open("r+b") as stream:
        stream.truncate(12 * 9 + 1)
    with (writer.path / "frames.jsonl").open("a", encoding="utf-8") as index:
        index.write('{"index":')
    recovered = storage.open_recording(writer.path)
    assert recovered["state"] == "partial"
    assert len(recovered["frames"]) == 9
    with (writer.path / "frames.bin").open("r+b") as stream:
        stream.write(b"break")
        with pytest.raises(ValueError, match="SHA-256"):
            storage.read_payload(stream, recovered["frames"][0])


def test_slow_writer_overflow_marks_partial(tmp_path, monkeypatch):
    reading, resume = Event(), Event()

    def blocked(payload):
        reading.set()
        assert resume.wait(2)
        return sha256(payload)

    monkeypatch.setattr(storage, "QUEUE_BYTES", 12)
    monkeypatch.setattr(storage, "sha256", blocked)
    writer = _writer(tmp_path)
    try:
        writer.offer(_frame())
        assert reading.wait(1)
        writer.offer(_frame(1))
        writer.offer(_frame(2))
        assert writer.status()["rejected"] == 1
        assert writer.queue.qsize() == 1
    finally:
        resume.set()
    assert writer.finished.wait(2)
    assert writer.status()["error"] == "recording queue overflow"
    assert writer.status()["written"] == 2
    assert storage.open_recording(writer.path)["state"] == "partial"


def test_disk_full_admission_and_write_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(storage.shutil, "disk_usage", lambda _: type("Usage", (), {"free": 20})())
    with pytest.raises(ValueError, match="Insufficient"):
        _writer(tmp_path)
    monkeypatch.undo()
    writer = _writer(tmp_path)
    writer.limit = 12
    writer.offer(_frame())
    writer.offer(_frame(1))
    assert writer.finished.wait(2)
    assert writer.status()["unwritten"] == 1
    assert len(storage.open_recording(writer.path)["frames"]) == 1


def test_fixture_archive_replay_and_interval_download(tmp_path, monkeypatch):
    from openflight import server
    from openflight.camera import continuous_recording_routes

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    monkeypatch.setattr(continuous_recording_routes, "_job", None)
    monkeypatch.setattr(continuous_recording_routes, "_producer_sha", lambda: "a" * 40)
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", tmp_path / "session.sqlite3")
    client = server.app.test_client()
    base = "/api/face-impact/camera-setup/"

    def action(name, data=None):
        response = client.post(base + name, json=data or {}, headers={"X-OpenFlight-Camera-Setup": "1"})
        assert response.status_code == 200, response.get_data(as_text=True)
        return response

    action("start", {"identity": "fixture:camera-setup-v1", "width": 320, "height": 200, "fps": 60})
    try:
        deadline = monotonic() + 2
        while server.windows_usb_runtime.delivered_size is None and monotonic() < deadline:
            sleep(.01)
        status = action("continuous-start", {"seconds": 2, "countdown": 0}).json
        writer = continuous_recording_routes._job
        while writer.written < 4 and monotonic() < deadline:
            sleep(.01)
        action("continuous-stop")
        assert writer.finished.wait(2)
        recording_id = status["id"]
        assert recording_id in action("continuous-list").json["recordings"]
        manifest = action("continuous-open", {"id": recording_id}).json
        assert manifest["state"] == "complete"
        png = action("continuous-frame", {"id": recording_id, "index": 1})
        assert png.data.startswith(b"\x89PNG")
        mask = action("continuous-frame", {"id": recording_id, "index": 1, "view": "mask", "threshold": 220})
        assert mask.headers["X-OpenFlight-Replay-Diagnostic"] == "Offline luminance mask"
        assert mask.data != png.data
        markers = action("continuous-frame", {"id": recording_id, "index": 1, "view": "markers",
                                              "threshold": 220, "marker_count": 3})
        assert markers.headers["X-OpenFlight-Replay-Diagnostic"] == "Candidate count or geometry ambiguous"
        assert action("continuous-frame", {"id": recording_id, "index": 1}).data == png.data
        report = action("continuous-analyze", {
            "id": recording_id, "threshold": 220, "minimum_area": 200, "marker_count": 4,
        }).json
        assert report["validation_status"] == "uncalibrated_diagnostic"
        assert report["indexed"] == len(manifest["frames"])
        assert report["unique_payloads"] == 1
        assert report["departure_candidate_index"] is None
        compact = action("continuous-analyze", {
            "id": recording_id, "threshold": 220, "minimum_area": 200, "marker_count": 4, "report_zip": True,
        })
        assert len(compact.data) < 10 * 1024**2
        with ZipFile(io.BytesIO(compact.data)) as archive:
            assert {"analysis.json", "observations.csv", "contact-sheet.png"} <= set(archive.namelist())
            assert json.loads(archive.read("analysis.json"))["recording_id"] == recording_id
            assert "original-window.json" not in archive.namelist()
        options = {
            "id": recording_id, "threshold": 220, "minimum_area": 200, "marker_count": 4,
            "report_zip": True, "original_center_frame": 0,
        }
        with_originals = action("continuous-analyze", options)
        assert with_originals.status_code == 200
        with ZipFile(io.BytesIO(with_originals.data)) as archive:
            assert archive.testzip() is None
            windows = json.loads(archive.read("original-window.json"))
            assert windows["complete_original_recording"] is False
            assert windows["selected_frame_index"] == 0
            assert windows["source_recording"]["mode"] == manifest["mode"]
            frames = windows["frames"]
            assert len(frames) == min(5, len(manifest["frames"]))
            for entry, source in zip(frames, manifest["frames"], strict=False):
                assert entry["index"] == source["index"]
                assert entry["driver_sample"] == source["driver_sample"]
                assert entry["host_timestamp_ns"] == source["host_timestamp_ns"]
                assert sha256(archive.read(entry["file"])).hexdigest() == entry["sha256"] == source["sha256"]
        for invalid_center in (False, None, -1, len(manifest["frames"])):
            response = client.post(
                base + "continuous-analyze",
                json={**options, "original_center_frame": invalid_center},
                headers={"X-OpenFlight-Camera-Setup": "1"},
            )
            assert response.status_code == 422
        from openflight.camera import recording_observations

        with monkeypatch.context() as limit:
            limit.setattr(recording_observations, "MAX_COMPACT_ORIGINAL_BYTES", 1)
            too_large = client.post(base + "continuous-analyze", json=options,
                                    headers={"X-OpenFlight-Camera-Setup": "1"})
            assert too_large.status_code == 422 and "36 MiB" in too_large.json["error"]
        ticket = action("continuous-export", {"id": recording_id, "first": 1, "last": 2}).json["download"]
        exported = client.get(ticket)
        assert exported.status_code == 200
        with ZipFile(io.BytesIO(exported.data)) as archive:
            selected = json.loads(archive.read("recording.json"))
            metadata = json.loads(archive.read("shot-metadata.json"))
            assert [entry["index"] for entry in selected["frames"]] == [1, 2]
            assert metadata["physically_validated"] is False
            assert metadata["sensor_exposure_timestamp"] is None
            assert metadata["frame_count"] == 2
            assert metadata["requested_fps"] == 60
            assert metadata["evidence_class"] == "unverified_camera_recording"
            for entry in selected["frames"]:
                assert sha256(archive.read(entry["file"])).hexdigest() == entry["sha256"]
        calibration = {"optics_candidate_json": "{\"board\":{\"square_size_mm\":15}}",
                       "annotations": {"fit_views": [{"index": 1}], "validation_views": []},
                       "failure": "Frame 1: checkerboard pose is ambiguous"}
        diagnostic = action("continuous-export", {"id": recording_id, "calibration_diagnostics": calibration})
        assert diagnostic.status_code == 200
        bundle = client.get(diagnostic.json["download"])
        assert bundle.status_code == 200 and bundle.headers["Cache-Control"] == "no-store"
        with ZipFile(io.BytesIO(bundle.data)) as archive:
            assert archive.testzip() is None
            report = json.loads(archive.read("calibration-diagnostics.json"))
            assert {key: report[key] for key in calibration} == calibration
            assert report["recording_id"] == recording_id and len(report["producer_sha"]) == 40
            entire = json.loads(archive.read("recording.json"))
            assert len(entire["frames"]) == len(manifest["frames"])
            for entry in entire["frames"]:
                assert sha256(archive.read(entry["file"])).hexdigest() == entry["sha256"]
        assert client.get(ticket).status_code == 404
    finally:
        action("stop")


def test_filesystem_failure_stops_and_recovers_partial_prefix(tmp_path, monkeypatch):
    from pathlib import Path

    original = Path.open

    class FullDisk:
        def __enter__(self):
            self.stream = original(self.path, "xb", buffering=0)
            return self

        def __exit__(self, *_error):
            self.stream.close()

        def write(self, payload):
            if self.stream.tell():
                self.stream.write(payload[:2])
                raise OSError("disk full")
            return self.stream.write(payload)

    def simulate(path, *args, **kwargs):
        if path.name == "frames.bin" and args == ("xb",):
            failure = FullDisk()
            failure.path = path
            return failure
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", simulate)
    writer = _writer(tmp_path)
    writer.offer(_frame(0))
    writer.offer(_frame(1))
    assert writer.finished.wait(2)
    assert writer.status()["error"] == "disk full"
    assert len(storage.open_recording(writer.path)["frames"]) == 1


def test_opt_in_shot_window_retains_exact_bytes_indexes_and_timestamps(tmp_path):
    retain = storage.LiveWindowRetention(tmp_path, 64, 12)
    rows = [(index + 801, _frame(index), index == 2) for index in range(4)]
    result = retain.save(
        {"mode": {"width": 4, "height": 2, "pixel_format": "NV12"}, "app_sha": "a" * 40,
         "source": "native_camera_diagnostic"},
        rows,
        {"analysis_window": {"confirmation_frame_index": 803}, "live_shot_id": "test-shot",
         "departure_bracket_indexes": [802, 803]},
    )
    manifest = storage.open_recording(tmp_path / result)
    assert manifest["state"] == "complete"
    assert not manifest["physically_validated"]
    assert manifest["capture_purpose"] == "automatic_shot_window"
    link = manifest["automatic_shot"]
    assert link["departure_bracket_indexes"] == [802, 803]
    assert link["replay_departure_bracket_indexes"] == [1, 2]
    assert link["replay_confirmation_frame_index"] == 2
    with (tmp_path / result / "frames.bin").open("rb") as stream:
        for index, row in enumerate(manifest["frames"]):
            _, frame, repeat = rows[index]
            assert row["index"] == index
            assert row["live_frame_index"] == 801 + index
            assert row["same_recent_luminance"] == repeat
            assert row["host_timestamp_ns"] == frame.host_timestamp_ns
            assert row["driver_sample"] == frame.driver_sample
            assert storage.read_payload(stream, row) == frame.native_payload


def test_failed_opt_in_retention_has_no_visible_recording_and_preserves_existing_media(tmp_path, monkeypatch):
    metadata = {"mode": {"width": 4, "height": 2, "pixel_format": "NV12"}}
    event = {"analysis_window": {"confirmation_frame_index": 1}, "departure_bracket_indexes": [0, 1]}
    retain = storage.LiveWindowRetention(tmp_path, 64, 12)
    rows = [(index, _frame(index), False) for index in range(3)]
    result = retain.save(metadata, rows, event)
    remaining = retain.remaining
    rows[1][1].driver_sample["python_received_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="receipt"):
        retain.save(metadata, rows, event)
    assert retain.remaining == remaining
    assert [file.parent.name for file in tmp_path.glob("*/recording.json")] == [result]
    assert not list(tmp_path.glob(".live-window-*"))
    with pytest.raises(ValueError, match="storage limit"):
        storage.LiveWindowRetention(tmp_path, True, 12)
    monkeypatch.setattr(storage.shutil, "disk_usage", lambda _: type("Usage", (), {"free": 12})())
    with pytest.raises(OSError, match="free space"):
        retain.save(metadata, rows, event)
    assert [file.parent.name for file in tmp_path.glob("*/recording.json")] == [result]


def test_checkerboard_sampling_keeps_exact_payloads_and_marks_intentional_skips(tmp_path, monkeypatch):
    from time import time_ns
    from types import SimpleNamespace

    clock = [100.0]
    monkeypatch.setattr(storage, "time", SimpleNamespace(perf_counter=lambda: clock[0], time_ns=time_ns))
    mode = {"pixel_format": "NV12"}
    writer = storage.ContinuousRecording(
        tmp_path, {"mode": mode, "requested_fps": 210}, 3, 0, 12, 210, purpose="optics_checkerboard",
    )
    for index, offset in enumerate((0., .04, .09, .18, .2, .4, .45, .6)):
        clock[0] = 100. + offset
        writer.offer(_frame(index))
    writer.stop()
    assert writer.finished.wait(2)
    manifest = storage.open_recording(writer.path)
    assert manifest["state"] == "complete"
    assert manifest["requested_fps"] == 210  # Exact camera mode, not the sampled view rate.
    assert manifest["capture_purpose"] == "optics_checkerboard"
    assert manifest["sampling"] == {"max_views_per_second": 6, "clock": "application_observation_time"}
    assert manifest["result"]["intentionally_unsampled"] == 4
    assert writer.status()["rejected"] == 0
    assert writer.estimated_bytes == 19 * 12
    with (writer.path / "frames.bin").open("rb") as stream:
        assert [storage.read_payload(stream, row) for row in manifest["frames"]] == [
            _frame(index).native_payload for index in (0, 3, 5, 7)
        ]
    metadata = storage.shot_metadata(manifest)
    assert metadata["capture_purpose"] == "optics_checkerboard"
    assert metadata["sensor_exposure_timestamp"] is None


def test_opt_in_candidate_window_archives_originals_without_creating_a_shot(tmp_path):
    recording = storage.LiveWindowRetention(tmp_path, 64, 12)
    rows = [(index + 801, _frame(index), False) for index in range(4)]
    result = recording.save_diagnostic(
        {"mode": {"width": 4, "height": 2, "pixel_format": "NV12"}, "source": "native_camera_diagnostic"},
        rows,
        {"departure_bracket_indexes": [802, 803], "decision": "rejected",
         "reason": "unconfirmed_ball_occlusion", "run_id": "test-run"},
    )
    manifest = storage.open_recording(tmp_path / result)
    assert manifest["state"] == "complete"
    assert manifest["capture_purpose"] == "automatic_candidate_diagnostic"
    assert "automatic_shot" not in manifest
    assert manifest["candidate_diagnostic"]["decision"] == "rejected"
    assert manifest["candidate_diagnostic"]["replay_departure_bracket_indexes"] == [1, 2]
    assert storage.shot_metadata(manifest)["candidate_diagnostic"]["reason"] == "unconfirmed_ball_occlusion"
    with (tmp_path / result / "frames.bin").open("rb") as stream:
        assert [storage.read_payload(stream, row) for row in manifest["frames"]] == [
            frame.native_payload for _, frame, _ in rows
        ]


def test_candidate_diagnostic_exports_but_cannot_be_used_as_calibration(local_review):  # noqa: F811
    from openflight.server import app

    _, path, call, _ = local_review
    retain = storage.LiveWindowRetention(path.parent, 64, 12)
    rows = [(index, _frame(index), False) for index in range(3)]
    result = retain.save_diagnostic(
        {"mode": {"width": 4, "height": 2, "pixel_format": "NV12"}, "source": "native_camera_diagnostic"},
        rows,
        {"departure_bracket_indexes": [0, 1], "decision": "rejected", "reason": "unconfirmed_ball_occlusion"},
    )
    payload = {"id": result}
    assert call("continuous-open", payload, desktop=False).status_code == 403
    assert call("continuous-open", payload).json["candidate_diagnostic"]["decision"] == "rejected"
    assert call("continuous-calibrate", payload).status_code == 422
    ticket = call("continuous-export", payload).json["download"]
    exported = app.test_client().get(ticket)
    assert exported.status_code == 200
    with ZipFile(io.BytesIO(exported.data)) as archive:
        assert archive.testzip() is None
        metadata = json.loads(archive.read("shot-metadata.json"))
        assert metadata["candidate_diagnostic"]["decision"] == "rejected"
        assert archive.read("frames/00000.bin") == rows[0][1].native_payload


def test_operator_candidate_review_is_exported_without_rewriting_originals(local_review):  # noqa: F811
    from openflight.server import app

    _, path, call, _ = local_review
    retain = storage.LiveWindowRetention(path.parent, 64, 12)
    rows = [(index, _frame(index), False) for index in range(3)]
    result = retain.save_diagnostic(
        {"mode": {"width": 4, "height": 2, "pixel_format": "NV12"}, "source": "native_camera_diagnostic"},
        rows,
        {"departure_bracket_indexes": [0, 1], "decision": "accepted", "reason": "departure_confirmed"},
    )
    manifest = path.parent / result / "recording.json"
    original = manifest.read_bytes()
    action = "continuous-candidate-review"
    payload = {"id": result, "classification": "false_trigger"}
    assert call(action, payload, desktop=False).status_code == 403
    assert call(action, {**payload, "classification": "physically_validated"}).status_code == 422
    assert call(action, {**payload, "id": path.name}).status_code == 422
    response = call(action, payload)
    assert response.status_code == 200 and response.json["candidate_review"]["classification"] == "false_trigger"
    opened = call("continuous-open", {"id": result}).json
    assert opened["candidate_review"]["review_source"] == "operator"
    assert opened["candidate_diagnostic"]["decision"] == "accepted"
    assert manifest.read_bytes() == original
    ticket = call("continuous-export", {"id": result}).json["download"]
    exported = app.test_client().get(ticket)
    with ZipFile(io.BytesIO(exported.data)) as archive:
        stored = json.loads(archive.read("shot-metadata.json"))
        assert stored["candidate_review"]["classification"] == "false_trigger"
        assert not stored["physically_validated"]
        assert archive.read("frames/00000.bin") == rows[0][1].native_payload


def test_run_diagnostic_bundle_joins_exact_originals_and_latest_operator_review(tmp_path):
    from openflight.camera.live_session_bundle import diagnostic_run_bundle

    retain = storage.LiveWindowRetention(tmp_path, 64, 12)
    rows = [(index, _frame(index), False) for index in range(3)]
    metadata = {"mode": {"width": 4, "height": 2, "pixel_format": "NV12"}, "source": "native_camera_diagnostic"}
    run_id = "a" * 32
    event = {"run_id": run_id, "departure_bracket_indexes": [0, 1], "decision": "rejected"}
    clip = retain.save_diagnostic(metadata, rows, event)
    wrong = retain.save_diagnostic(metadata, rows, {**event, "run_id": "b" * 32})
    storage.review_live_candidate(tmp_path / clip, "true_hit")
    report = {"run_id": run_id, "schema": "openflight-live-run-diagnostics-v1", "native_media_included": False}
    with pytest.raises(ValueError, match="different run"):
        diagnostic_run_bundle(tmp_path, report, [wrong])
    with diagnostic_run_bundle(tmp_path, report, [clip])[0] as raw, ZipFile(raw) as bundle:
        assert bundle.testzip() is None
        assert json.loads(bundle.read("run-diagnostics.json")) == report
        assert json.loads(bundle.read("manifest.json"))["candidate_recordings"] == 1
        candidate = json.loads(bundle.read(f"originals/{clip}/shot-metadata.json"))
        assert candidate["candidate_diagnostic"]["decision"] == "rejected"
        assert candidate["candidate_review"]["classification"] == "true_hit"
        assert bundle.read(f"originals/{clip}/frames/00000.bin") == rows[0][1].native_payload
