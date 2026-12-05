"""Download local session evidence as it was saved, with optional original frame bytes."""

import json
import shutil
from tempfile import SpooledTemporaryFile, TemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from .continuous_recording import RESERVE_BYTES, open_recording, read_payload, shot_metadata
from .live_result_csv import _identity, render_csv, selected_live_rows

MAX_MEDIA_BYTES = 2 * 1024**3


def _write_clip(package, path, manifest, shot_id):
    prefix = f"originals/{shot_id}"
    entries = manifest["frames"]
    with (path / "frames.bin").open("rb") as stream:
        for entry in entries:
            package.writestr(f"{prefix}/frames/{entry['index']:05}.bin", read_payload(stream, entry))
    exported = {
        **manifest,
        "interval": [0, len(entries) - 1],
        "frames": [{**row, "file": f"frames/{row['index']:05}.bin"} for row in entries],
    }
    package.writestr(f"{prefix}/recording.json", json.dumps(exported, allow_nan=False))
    package.writestr(f"{prefix}/shot-metadata.json", json.dumps(shot_metadata(exported), allow_nan=False))


def _with_optional_media(rows, package, root, include, stats):
    for row in rows:
        evidence = row["evidence"]
        shot = evidence["shot_id"]
        clip = evidence.get("replay_recording_id")
        if include and _identity(shot) and _identity(clip):
            path = root / clip
            if (path / "recording.json").is_file():
                manifest = open_recording(path)
                automatic = manifest.get("automatic_shot") or {}
                if (manifest.get("state") != "complete" or automatic.get("live_shot_id") != shot
                        or manifest.get("camera_session_id") != evidence.get("session_id") or not manifest["frames"]):
                    raise ValueError("A retained clip failed its recording-to-shot identity check")
                needed = sum(frame["size"] for frame in manifest["frames"])
                if stats["original_payload_bytes"] + needed > MAX_MEDIA_BYTES:
                    raise ValueError("This selection exceeds 2 GiB of originals. Choose fewer shots or export results only.")
                if shutil.disk_usage(root).free < needed + RESERVE_BYTES:
                    raise OSError("Insufficient free disk space for original shot frames")
                _write_clip(package, path, manifest, shot)
                stats["original_payload_bytes"] += needed
                stats["original_clips"] += 1
        stats["shots"] += 1
        yield row


def session_bundle(archive, root, selection, include_originals):
    """Build a bounded-memory ZIP without altering local rows, profiles or recordings."""
    session_id, rows = selected_live_rows(archive, selection)
    root.mkdir(exist_ok=True, parents=True)
    stats = {"shots": 0, "original_clips": 0, "original_payload_bytes": 0}
    output = TemporaryFile(mode="w+b", dir=root)
    try:
        with (
            ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=3) as package,
            SpooledTemporaryFile(max_size=1 << 20, mode="w+b", dir=root) as results,
            SpooledTemporaryFile(max_size=1 << 20, mode="w+b", dir=root) as saved,
        ):
            def capture_rows():
                for row in _with_optional_media(rows, package, root, include_originals, stats):
                    saved.write((json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode())
                    yield row

            for csv_line in render_csv(capture_rows()):
                results.write(csv_line.encode())
            for name, stream in (("shots.csv", results), ("saved-evidence.jsonl", saved)):
                stream.seek(0)
                with package.open(name, "w", force_zip64=True) as destination:
                    shutil.copyfileobj(stream, destination)
            package.writestr("manifest.json", json.dumps({
                "schema": "openflight-session-evidence-export-v1",
                "session_id": session_id,
                "selected_shots_only": "shot_ids" in selection,
                "originals_requested": include_originals,
                **stats,
                "shots_without_included_originals": stats["shots"] - stats["original_clips"],
                "physical_accuracy_validated_by_export": False,
                "sensor_exposure_timing_verified": False,
                "note": "The CSV labels eligible estimates. JSONL preserves the evidence and calibration identifiers "
                        "as saved, not as ground truth. Missing originals and unsaved tracking cannot be reconstructed.",
            }, indent=2))
        length = output.tell()
        output.seek(0)
        return session_id, output, length
    except Exception:
        output.close()
        raise
