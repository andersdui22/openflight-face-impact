"""Install a byte-verifiable copy of an OpenFlight original replay export."""

import json
import math
import re
import shutil
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from .continuous_recording import MAX_BYTES, MAX_FRAMES, RESERVE_BYTES, _write_json
from .windows_media_foundation import validated_mode

IMPORTED_RECORDING_SOURCE = "imported_original_replay"
MAX_MANIFEST = 32 * 1024**2
MAX_UPLOAD = MAX_BYTES + MAX_MANIFEST + 8 * 1024**2
_BLOCK = 1024**2
_DIGEST = re.compile(r"[a-f0-9]{64}")
_DRIVER_INT_KEYS = ("sample_time_100ns", "delivery_sequence", "native_callback_qpc_ticks", "qpc_frequency_hz")


def _require_value(value, name):
    if value is not None and (not isinstance(value, dict) or len(json.dumps(value)) > 8192):
        raise ValueError(f"Original recording has invalid {name}")
    return value


def _native_frame_size(mode):
    if isinstance(mode, dict) and mode.get("pixel_format") == "GRAY8":
        width, height = mode.get("width"), mode.get("height")
        if (type(width) is int and type(height) is int and 1 <= width <= 1920
                and 1 <= height <= 1080):
            return width * height
        raise ValueError("Invalid original grayscale dimensions")
    native = validated_mode(mode)
    if mode.get("pixel_format") != native.settings()["pixel_format"]:
        raise ValueError("Original native mode and pixel format do not match")
    pixels = native.width * native.height
    if mode["pixel_format"] == "NV12":
        if native.width % 2 or native.height % 2:
            raise ValueError("Invalid original NV12 dimensions")
        return pixels * 3 // 2
    if mode["pixel_format"] == "YUY2":
        if native.width % 2:
            raise ValueError("Invalid original YUY2 dimensions")
        return pixels * 2
    raise ValueError("Original ZIP import supports NV12, YUY2 and grayscale, not compressed camera modes")


def _driver_sample(data):
    row = _require_value(data, "driver sample")
    if row and (
        any(row.get(key) is not None and (type(row[key]) is not int or not -(2**63) <= row[key] < 2**64)
            for key in _DRIVER_INT_KEYS)
        or (row.get("discontinuity") is not None and type(row["discontinuity"]) is not bool)
    ):
        raise ValueError("Original recording has invalid driver timestamps")
    return row


def _archive_members(archive):
    infos = archive.infolist()
    items = {item.filename: item for item in infos}
    if (len(items) != len(infos) or len(items) > MAX_FRAMES + 2 or any(
        item.compress_type not in (ZIP_STORED, ZIP_DEFLATED) or item.flag_bits & 1
        for item in infos
    )):
        raise ValueError("Original ZIP has duplicate, encrypted or unsupported members")
    manifest = items.get("recording.json")
    if manifest is None or not 1 <= manifest.file_size <= MAX_MANIFEST:
        raise ValueError("Original recording.json is missing or oversized")
    optional = items.get("shot-metadata.json")
    if optional is not None:
        if optional.file_size > 256 * 1024:
            raise ValueError("Original shot metadata is oversized")
        archive.read(optional)
    return items, json.loads(archive.read(manifest))


def _frame_index(archive, manifest):
    mode, raw_frames = manifest.get("mode"), manifest.get("frames")
    if not isinstance(raw_frames, list) or not 1 <= len(raw_frames) <= MAX_FRAMES:
        raise ValueError("Original recording has no valid frame list")
    frame_size = _native_frame_size(mode)
    first, last = manifest.get("interval", [0, len(raw_frames) - 1])
    if (
        type(first) is not int or type(last) is not int or first < 0 or last >= MAX_FRAMES
        or last - first + 1 != len(raw_frames) or frame_size * len(raw_frames) > MAX_BYTES
    ):
        raise ValueError("Original recording interval is invalid")
    entries, files = [], set()
    for local_index, row in enumerate(raw_frames):
        source_index = first + local_index
        try:
            filename = row["file"]
            digest = row["sha256"]
            host = row["host_timestamp_ns"]
            size = row["size"]
            driver = _driver_sample(row.get("driver_sample"))
            original_index = row.get("original_export_frame_index", source_index)
            if (
                type(row["index"]) is not int or row["index"] != source_index
                or type(original_index) is not int or not 0 <= original_index < MAX_FRAMES
                or (entries and original_index != entries[-1]["original_export_frame_index"] + 1)
                or filename != f"frames/{source_index:05}.bin"
                or type(host) is not int or not 0 <= host < 2**64
                or type(size) is not int or size != frame_size
                or not isinstance(digest, str) or not _DIGEST.fullmatch(digest)
                or archive[filename].file_size != frame_size
                or (driver and driver.get("python_received_sha256") not in (None, digest))
            ):
                raise ValueError("Original frame size, index, timing or hash metadata is invalid")
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError("Original frame manifest refers to an invalid payload") from error
        files.add(filename)
        entries.append({
            "index": local_index, "original_export_frame_index": original_index, "offset": local_index * frame_size,
            "size": size, "sha256": digest, "host_timestamp_ns": host, "driver_sample": driver,
            **({"live_frame_index": row["live_frame_index"]}
               if type(row.get("live_frame_index")) is int and row["live_frame_index"] >= 0 else {}),
        })
    if set(archive).difference(files, ("recording.json", "shot-metadata.json")):
        raise ValueError("Original ZIP contains files not listed in the recording")
    return first, frame_size, entries


def _import_metadata(manifest, entries, first, recording_id, archive_sha):
    producer = manifest.get("app_sha")
    source_id = manifest.get("id")
    source = manifest.get("source")
    fps = manifest.get("requested_fps")
    prior = _require_value(manifest.get("import_provenance"), "import provenance")
    if (
        not isinstance(source_id, str) or not re.fullmatch(r"[a-f0-9]{32}", source_id)
        or source not in ("native_camera_diagnostic", "synthetic_camera_setup_fixture", IMPORTED_RECORDING_SOURCE)
        or not isinstance(producer, str) or not re.fullmatch(r"[a-f0-9]{40}|unknown", producer)
        or type(fps) not in (int, float) or not math.isfinite(fps) or not 1 <= fps <= 2000
    ):
        raise ValueError("Original recording producer or mode metadata is invalid")
    metadata = {
        "schema": "openflight-continuous-v1", "id": recording_id, "source": IMPORTED_RECORDING_SOURCE,
        "physically_validated": False, "mode": manifest["mode"], "app_sha": producer, "requested_fps": fps,
        "identity": _require_value(manifest.get("identity"), "camera identity") or {},
        "driver_controls": _require_value(manifest.get("driver_controls"), "driver controls"),
        "exposure_mode": _require_value(manifest.get("exposure_mode"), "exposure mode"),
        "import_provenance": {
            "source_recording_id": source_id, "archive_sha256": archive_sha, "source": source,
            "original_first_index": entries[0]["original_export_frame_index"],
            "original_last_index": entries[-1]["original_export_frame_index"],
            "original_recording_state": manifest.get("state") if manifest.get("state") in ("complete", "partial") else "unknown",
        },
    }
    if prior and source == IMPORTED_RECORDING_SOURCE and isinstance(prior.get("source_recording_id"), str):
        root_id = prior["source_recording_id"]
        if re.fullmatch(r"[a-f0-9]{32}", root_id):
            metadata["import_provenance"]["prior_source_recording_id"] = root_id
    if type(manifest.get("created_unix_ns")) is int and 0 <= manifest["created_unix_ns"] < 2**64:
        metadata["created_unix_ns"] = manifest["created_unix_ns"]
    if manifest.get("capture_purpose") == "optics_checkerboard":
        metadata["capture_purpose"] = "optics_checkerboard"
        metadata["sampling"] = _require_value(manifest.get("sampling"), "checkerboard sampling")
    automatic = _require_value(manifest.get("automatic_shot"), "automatic shot information")
    replay = _replay_automatic_metadata(automatic, first, len(entries))
    if replay:
        metadata["automatic_shot"] = replay
    return metadata


def _replay_automatic_metadata(automatic, first, count):
    if not automatic:
        return None
    bracket = automatic.get("replay_departure_bracket_indexes")
    settings = _require_value(automatic.get("detection_settings"), "detection settings")
    if (not isinstance(bracket, list) or len(bracket) != 2 or not all(type(value) is int for value in bracket)
            or not first <= bracket[0] < bracket[1] < first + count):
        return None
    replay = {"replay_departure_bracket_indexes": [value - first for value in bracket]}
    if settings:
        replay["detection_settings"] = settings
    confirm = automatic.get("replay_confirmation_frame_index")
    if (type(confirm) is int and confirm == bracket[1] + 1 and bracket[1] == bracket[0] + 1
            and confirm < first + count):
        replay["replay_confirmation_frame_index"] = confirm - first
    return replay


def _copy_archive_stream(source, raw, expected):
    digest = sha256()
    remaining = expected
    while remaining:
        part = source.read(min(_BLOCK, remaining))
        if not part:
            raise ValueError("Original ZIP upload ended before its declared length")
        raw.write(part)
        digest.update(part)
        remaining -= len(part)
    raw.flush()
    raw.seek(0)
    return digest.hexdigest()


def import_original_recording(root: Path, source, expected: int):
    """Stream an export through hidden staging; incomplete copies never appear in Replay."""
    if type(expected) is not int or not 1 <= expected <= MAX_UPLOAD:
        raise ValueError("Original ZIP is empty or exceeds the supported size")
    staging = root / ".original-import-staging"
    staging.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(staging).free < expected + RESERVE_BYTES:
        raise OSError("Insufficient free space for original recording import")
    recording_id = uuid4().hex
    with TemporaryDirectory(dir=staging) as temporary:
        state = Path(temporary)
        copied = state / "copy"
        copied.mkdir()
        with (state / "input.zip").open("w+b") as incoming:
            digest = _copy_archive_stream(source, incoming, expected)
            try:
                with ZipFile(incoming) as archive:
                    contents, manifest = _archive_members(archive)
                    if not isinstance(manifest, dict) or manifest.get("schema") != "openflight-continuous-v1":
                        raise ValueError("Choose an original OpenFlight continuous recording export")
                    first, frame_size, entries = _frame_index(contents, manifest)
                    metadata = _import_metadata(manifest, entries, first, recording_id, digest)
                    if shutil.disk_usage(staging).free < frame_size * len(entries) + RESERVE_BYTES:
                        raise OSError("Insufficient free space for verified frame payloads")
                    with (copied / "frames.bin").open("wb") as stream, (copied / "frames.jsonl").open(
                        "w", encoding="utf-8"
                    ) as index:
                        for local, entry in enumerate(entries):
                            raw = archive.read(f"frames/{first + local:05}.bin")
                            if len(raw) != frame_size or sha256(raw).hexdigest() != entry["sha256"]:
                                raise ValueError(f"Original frame {first + local} failed SHA-256 verification")
                            stream.write(raw)
                            index.write(json.dumps(entry, allow_nan=False, separators=(",", ":")) + "\n")
            except BadZipFile as error:
                raise ValueError("Original ZIP failed archive or CRC verification") from error
        _write_json(copied / "recording.json", metadata)
        _write_json(copied / "result.json", {"state": "complete", "written": len(entries),
                                                  "received": len(entries), "rejected": 0, "error": None})
        copied.rename(root / recording_id)
    return {"recording_id": recording_id, "frames": len(entries), "archive_sha256": digest}
