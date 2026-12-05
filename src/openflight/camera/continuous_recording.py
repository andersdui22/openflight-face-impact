"""Versioned diagnostic recording sidecars for the existing offline archive."""

from __future__ import annotations

import json
import shutil
import threading
import time
from hashlib import sha256
from math import ceil
from pathlib import Path
from queue import Empty, Full, Queue
from tempfile import TemporaryDirectory
from uuid import uuid4

MAX_SECONDS = 15
MAX_BYTES = 2 * 1024**3
MAX_FRAMES = 16_384
QUEUE_BYTES = 32 * 1024**2
RESERVE_BYTES = 64 * 1024**2
CHECKERBOARD_PURPOSE = "optics_checkerboard"
LIVE_DIAGNOSTIC_PURPOSE = "automatic_candidate_diagnostic"
CHECKERBOARD_VIEWS_PER_SECOND = 6


def _write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


class ContinuousRecording:
    """Bounded writer for native bytes already owned by the camera reader."""

    def __init__(self, root, metadata, seconds, countdown, max_frame_bytes, fps, *, purpose=None):
        if not 1 <= seconds <= MAX_SECONDS or countdown not in (0, 3, 5, 10):
            raise ValueError("Recording duration must be 1–15 seconds; countdown must be 0, 3, 5 or 10")
        if purpose not in (None, CHECKERBOARD_PURPOSE):
            raise ValueError("Unsupported recording purpose")
        self.purpose = purpose
        self.sample_rate = CHECKERBOARD_VIEWS_PER_SECOND if purpose == CHECKERBOARD_PURPOSE else None
        self.estimated_bytes = (max_frame_bytes * (ceil(self.sample_rate * seconds) + 1)
                                if self.sample_rate else int(max_frame_bytes * fps * seconds))
        if self.estimated_bytes > MAX_BYTES:
            raise ValueError("This mode requires a shorter recording to stay within 2 GiB")
        root.mkdir(parents=True, exist_ok=True)
        self.free_bytes_at_start = shutil.disk_usage(root).free
        if self.free_bytes_at_start < self.estimated_bytes + RESERVE_BYTES:
            raise ValueError("Insufficient free space for this recording and disk reserve")
        self.path = root / uuid4().hex
        self.path.mkdir()
        self.limit = min(MAX_BYTES, self.free_bytes_at_start - RESERVE_BYTES)
        self.max_frame_bytes = max_frame_bytes
        self.started_at = time.perf_counter() + countdown
        self.ends_at = self.started_at + seconds
        self.next_sample_at = self.started_at
        self.intentionally_unsampled = 0
        self.seconds = seconds
        self.queue = Queue(maxsize=max(1, min(256, QUEUE_BYTES // max_frame_bytes)))
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.finished = threading.Event()
        self.received = 0
        self.written = 0
        self.written_bytes = 0
        self.rejected = 0
        self.error = None
        self.stopped_at = None
        self.synthetic_fixture = metadata["mode"]["pixel_format"] == "GRAY8"
        self.metadata = {
            **metadata, "schema": "openflight-continuous-v1", "id": self.path.name,
            "physically_validated": False, "created_unix_ns": time.time_ns(),
            **({
                "capture_purpose": self.purpose,
                "sampling": {"max_views_per_second": self.sample_rate, "clock": "application_observation_time"},
            } if self.sample_rate else {}),
        }
        _write_json(self.path / "recording.json", self.metadata)
        self.worker = threading.Thread(target=self._write, name="face-impact-recording-writer", daemon=True)
        self.worker.start()

    def offer(self, frame):
        """Enqueue a reference without hashing, copying, or touching the filesystem."""
        now = time.perf_counter()
        if now < self.started_at:
            return
        with self.lock:
            if self.stopped.is_set() or now >= self.ends_at:
                return
            if self.sample_rate:
                if now < self.next_sample_at:
                    self.intentionally_unsampled += 1
                    return
                self.next_sample_at = now + 1 / self.sample_rate
            self.received += 1
            size = frame.image.nbytes if self.synthetic_fixture else len(frame.native_payload or b"")
            if not 0 < size <= self.max_frame_bytes or self.received > MAX_FRAMES:
                self.rejected += 1
                self.stop("invalid native payload or recording frame limit")
                return
            try:
                self.queue.put_nowait(frame)
            except Full:
                self.rejected += 1
                self.stop("recording queue overflow")

    def stop(self, error=None):
        if error is not None and self.error is None:
            self.error = error
        if self.stopped_at is None:
            self.stopped_at = time.perf_counter()
        self.stopped.set()

    def status(self):
        now = time.perf_counter()
        state = "countdown" if now < self.started_at else "recording"
        if self.finished.is_set():
            state = "partial" if self.error else "complete"
        elif self.stopped.is_set() or now >= self.ends_at:
            state = "finalizing"
        return {
            "id": self.path.name, "state": state, "seconds": self.seconds,
            "countdown_remaining": max(0, self.started_at - now) if state == "countdown" else 0,
            "elapsed_seconds": max(0, min(self.seconds, (self.stopped_at or now) - self.started_at)),
            "estimated_bytes": self.estimated_bytes, "free_bytes_at_start": self.free_bytes_at_start,
            "received": self.received, "written": self.written, "written_bytes": self.written_bytes,
            "queue_depth": self.queue.qsize(), "queue_capacity": self.queue.maxsize,
            "rejected": self.rejected, "unwritten": self.received - self.written if self.finished.is_set() else None,
            "error": self.error,
            **({"capture_purpose": self.purpose, "intentionally_unsampled": self.intentionally_unsampled}
               if self.sample_rate else {}),
        }

    def _write(self):
        try:
            with (self.path / "frames.bin").open("xb", buffering=0) as payloads, (
                self.path / "frames.jsonl"
            ).open("x", encoding="utf-8") as index:
                while True:
                    with self.lock:
                        if time.perf_counter() >= self.ends_at:
                            self.stop()
                        if self.stopped.is_set() and self.queue.empty():
                            break
                    try:
                        frame = self.queue.get(timeout=0.05)
                    except Empty:
                        continue
                    payload = frame.image.tobytes() if self.synthetic_fixture else frame.native_payload
                    if self.written_bytes + len(payload) > self.limit:
                        raise OSError("recording exceeded disk budget")
                    checksum = sha256(payload).hexdigest()
                    sample = frame.driver_sample
                    receipt = (sample or {}).get("python_received_sha256")
                    if receipt is not None and checksum != receipt:
                        raise ValueError("native payload differs from the Python receipt")
                    if payloads.write(payload) != len(payload):
                        raise OSError("short disk write")
                    entry = {
                        "index": self.written, "offset": self.written_bytes, "size": len(payload),
                        "sha256": checksum, "host_timestamp_ns": frame.host_timestamp_ns, "driver_sample": sample,
                    }
                    index.write(json.dumps(entry, allow_nan=False) + "\n")
                    index.flush()
                    self.written += 1
                    self.written_bytes += len(payload)
        except (OSError, ValueError) as error:
            with self.lock:
                self.stop(str(error))
                while not self.queue.empty():
                    self.queue.get_nowait()
        finally:
            if not self.written and self.error is None:
                self.stop("no frames written")
            try:
                _write_json(self.path / "result.json", {
                    "state": "partial" if self.error else "complete",
                    "written": self.written, "received": self.received,
                    "rejected": self.rejected, "error": self.error,
                    **({"intentionally_unsampled": self.intentionally_unsampled} if self.sample_rate else {}),
                })
            except OSError as error:
                self.stop(str(error))
            self.finished.set()


class LiveWindowRetention:
    """Explicit local retention for one automatic run, using the existing Replay archive."""

    def __init__(self, root, limit_mib, max_frame_bytes):
        if not isinstance(limit_mib, int) or isinstance(limit_mib, bool) or not 1 <= limit_mib <= 4096:
            raise ValueError("Set an automatic clip storage limit of 1–4096 MiB per run")
        self.root = root
        self.remaining = limit_mib * 1024**2
        self.max_frame_bytes = max_frame_bytes

    def save(self, metadata, rows, event):
        """Write byte-identical originals and publish the directory only after completion."""
        first = rows[0][0] if rows else 0
        return self._save(metadata, rows, {
            "capture_purpose": "automatic_shot_window",
            "automatic_shot": {
                **event,
                "replay_departure_bracket_indexes": [index - first for index in event["departure_bracket_indexes"]],
                "replay_confirmation_frame_index": event["analysis_window"]["confirmation_frame_index"] - first,
            },
        })

    def save_diagnostic(self, metadata, rows, event):
        """Keep diagnostic media outside the accepted shot and measurement archive."""
        first = rows[0][0] if rows else 0
        last = rows[-1][0] if rows else -1
        return self._save(metadata, rows, {
            "capture_purpose": LIVE_DIAGNOSTIC_PURPOSE,
            "candidate_diagnostic": {
                **event,
                "replay_departure_bracket_indexes": [
                    index - first if first <= index <= last else None
                    for index in event["departure_bracket_indexes"]
                ],
            },
        })

    def _save(self, metadata, rows, purpose):
        synthetic = metadata["mode"]["pixel_format"] == "GRAY8"
        payload_bytes = [
            frame.image.nbytes if synthetic else len(frame.native_payload or b"")
            for _, frame, _ in rows
        ]
        if not rows or any(not 0 < size <= self.max_frame_bytes for size in payload_bytes):
            raise ValueError("A frame has no valid original camera payload")
        bytes_required = sum(payload_bytes)
        if bytes_required > self.remaining:
            raise ValueError("Automatic original-clip storage limit reached for this run")
        first = rows[0][0]
        if any(source_index != first + index for index, (source_index, _, _) in enumerate(rows)):
            raise ValueError("The live clip contains a processing gap")
        staging = self.root / ".automatic-staging"
        staging.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(staging).free < bytes_required + RESERVE_BYTES:
            raise OSError("Insufficient free space for the original clip and disk reserve")
        recording_id = uuid4().hex
        with TemporaryDirectory(dir=staging) as temporary:
            path = Path(temporary)
            self._write_frames(path, rows, synthetic)
            _write_json(path / "recording.json", {
                **metadata, "schema": "openflight-continuous-v1", "id": recording_id,
                "physically_validated": False, "created_unix_ns": time.time_ns(),
                **purpose,
            })
            _write_json(path / "result.json", {
                "state": "complete", "written": len(rows), "received": len(rows),
                "rejected": 0, "error": None,
            })
            path.rename(self.root / recording_id)
        self.remaining -= bytes_required
        return recording_id

    @staticmethod
    def _write_frames(path, rows, synthetic):
        offset = 0
        with (path / "frames.bin").open("xb", buffering=0) as payloads, (
            path / "frames.jsonl"
        ).open("x", encoding="utf-8") as index_stream:
            for index, (source_index, frame, repeat) in enumerate(rows):
                payload = frame.image.tobytes() if synthetic else frame.native_payload
                checksum = sha256(payload).hexdigest()
                sample = frame.driver_sample
                receipt = (sample or {}).get("python_received_sha256")
                if receipt is not None and checksum != receipt:
                    raise ValueError("Native payload differs from the Python receipt")
                if payloads.write(payload) != len(payload):
                    raise OSError("Short disk write while retaining original clip")
                index_stream.write(json.dumps({
                    "index": index, "offset": offset, "size": len(payload), "sha256": checksum,
                    "host_timestamp_ns": frame.host_timestamp_ns, "driver_sample": sample,
                    "live_frame_index": source_index, "same_recent_luminance": repeat,
                }, allow_nan=False) + "\n")
                offset += len(payload)


def review_live_candidate(path, classification):
    """Persist an operator annotation separately from the original capture."""
    if classification not in ("true_hit", "false_trigger", "uncertain"):
        raise ValueError("Choose real shot, false trigger, or uncertain")
    review = {
        "schema": "openflight-candidate-review-v1", "review_source": "operator",
        "classification": classification, "reviewed_unix_ns": time.time_ns(),
        "physically_validated": False,
    }
    _write_json(path / "candidate-review.json", review)
    return review


def read_live_candidate_review(path):
    """Read the latest optional annotation without reopening the frame index."""
    try:
        return json.loads((path / "candidate-review.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def shot_metadata(manifest):
    """Compact export note. Host times are not sensor exposure times."""
    frames = manifest.get("frames") or []
    hosts = [
        frame["host_timestamp_ns"] for frame in frames
        if type(frame.get("host_timestamp_ns")) is int
    ]
    return {
        "schema": "openflight-shot-export-v1",
        "evidence_class": "unverified_camera_recording",
        "physically_validated": False,
        "sensor_exposure_timestamp": None,
        "note": "Host timestamps are not sensor exposure times. This ZIP is not a face-impact measurement.",
        "recording_id": manifest.get("id"),
        "recording_state": manifest.get("state"),
        "source": manifest.get("source"),
        "app_sha": manifest.get("app_sha"),
        "created_unix_ns": manifest.get("created_unix_ns"),
        "requested_fps": manifest.get("requested_fps"),
        "mode": manifest.get("mode"),
        "driver_controls": manifest.get("driver_controls"),
        "exposure_mode": manifest.get("exposure_mode"),
        "frame_count": len(frames),
        "first_host_timestamp_ns": hosts[0] if hosts else None,
        "last_host_timestamp_ns": hosts[-1] if hosts else None,
        "interval": manifest.get("interval"),
        **({"capture_purpose": manifest["capture_purpose"], "sampling": manifest["sampling"]}
           if manifest.get("capture_purpose") == CHECKERBOARD_PURPOSE else {}),
        **({"automatic_shot": manifest["automatic_shot"]} if "automatic_shot" in manifest else {}),
        **({"capture_purpose": LIVE_DIAGNOSTIC_PURPOSE, "candidate_diagnostic": manifest["candidate_diagnostic"],
            "candidate_review": manifest.get("candidate_review")}
           if manifest.get("capture_purpose") == LIVE_DIAGNOSTIC_PURPOSE else {}),
    }


def open_recording(path):
    """Recover the indexed prefix. Ignore an interrupted index line or payload tail."""
    metadata = json.loads((path / "recording.json").read_text(encoding="utf-8"))
    if metadata.get("schema") != "openflight-continuous-v1":
        raise ValueError("Unsupported continuous recording format")
    entries = []
    end = 0
    payload_path = path / "frames.bin"
    index_path = path / "frames.jsonl"
    if payload_path.exists() and index_path.exists():
        available = payload_path.stat().st_size
        with index_path.open("rb") as stream:
            for _ in range(MAX_FRAMES):
                line = stream.readline(16_384)
                if not line.endswith(b"\n"):
                    break
                try:
                    entry = json.loads(line)
                    size = entry["size"]
                    if (entry["index"] != len(entries) or entry["offset"] != end
                            or type(size) is not int or not 1 <= size <= 1920 * 1080 * 4
                            or end + size > min(available, MAX_BYTES)):
                        break
                except (ValueError, KeyError, TypeError):
                    break
                entries.append(entry)
                end += size
    result_path = path / "result.json"
    result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {}
    state = "complete" if result.get("state") == "complete" and len(entries) == result.get("written") else "partial"
    return {**metadata, "state": state, "result": result, "frames": entries}


def read_payload(stream, entry):
    stream.seek(entry["offset"])
    payload = stream.read(entry["size"])
    if sha256(payload).hexdigest() != entry["sha256"]:
        raise ValueError("Recording frame failed SHA-256 verification")
    return payload
