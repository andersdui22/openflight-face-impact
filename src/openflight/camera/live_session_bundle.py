"""Download local session evidence as it was saved, with optional original frame bytes."""

import json
import shutil
from tempfile import SpooledTemporaryFile, TemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from .continuous_recording import (
    LIVE_DIAGNOSTIC_PURPOSE,
    RESERVE_BYTES,
    open_recording,
    read_live_candidate_review,
    read_payload,
    shot_metadata,
)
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


def _write_run_results(package, archive, report, root, include, stats):
    session = report.get("camera_session_id")
    if not _identity(session):
        raise ValueError("The diagnostic snapshot has no valid camera session identity")
    rows = (row for row in archive.iter_shots(
        "real_live", filters={"session_id": session}, include_excluded=True,
    ) if row["provenance"].get("live_run_id") == report["run_id"])
    with (
        SpooledTemporaryFile(max_size=1 << 20, mode="w+b", dir=root) as csv_file,
        SpooledTemporaryFile(max_size=1 << 20, mode="w+b", dir=root) as evidence_file,
    ):
        def capture():
            for row in _with_optional_media(rows, package, root, include, stats):
                evidence_file.write((json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode())
                yield row

        for line in render_csv(capture()):
            csv_file.write(line.encode())
        for name, stream in (("shots.csv", csv_file), ("saved-evidence.jsonl", evidence_file)):
            stream.seek(0)
            with package.open(name, "w", force_zip64=True) as destination:
                shutil.copyfileobj(stream, destination)


def diagnostic_run_bundle(root, report, recording_ids, *, archive=None, include_originals=False):
    """Export decisions and optionally saved shots and originals from this exact run."""
    run_id = report.get("run_id")
    if not _identity(run_id):
        raise ValueError("The diagnostic snapshot has no valid run identity")
    root.mkdir(exist_ok=True, parents=True)
    total_bytes = 0
    output = TemporaryFile(mode="w+b", dir=root)
    try:
        with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=3) as package:
            package.writestr("run-diagnostics.json", json.dumps(report, allow_nan=False))
            for clip in recording_ids:
                if not _identity(clip):
                    raise ValueError("Invalid candidate recording identity")
                path = root / clip
                manifest = open_recording(path)
                if (manifest.get("capture_purpose") != LIVE_DIAGNOSTIC_PURPOSE
                        or manifest.get("candidate_diagnostic", {}).get("run_id") != run_id
                        or manifest.get("id") != clip
                        or manifest["state"] != "complete"
                        or not manifest["frames"]):
                    raise ValueError("Candidate recording belongs to a different run or is incomplete")
                needed = sum(frame["size"] for frame in manifest["frames"])
                total_bytes += needed
                if total_bytes > MAX_MEDIA_BYTES:
                    raise ValueError("This run exceeds 2 GiB of originals. Export candidate clips individually.")
                if shutil.disk_usage(root).free < needed + RESERVE_BYTES:
                    raise OSError("Insufficient free disk space for original candidate clips")
                _write_clip(package, path, {**manifest, "candidate_review": read_live_candidate_review(path)}, clip)
            stats = {"shots": 0, "original_clips": 0, "original_payload_bytes": total_bytes}
            if archive is not None:
                _write_run_results(package, archive, report, root, include_originals, stats)
            package.writestr("manifest.json", json.dumps({
                "schema": "openflight-run-evidence-export-v1",
                **({
                    "camera_session_id": report["camera_session_id"],
                    "saved_shots": stats["shots"], "saved_shot_original_clips": stats["original_clips"],
                    "originals_requested": include_originals,
                } if archive is not None else {}),
                "run_id": run_id, "candidate_recordings": len(recording_ids),
                "retained_recordings_not_included": max(
                    0, report.get("candidate_diagnostic_recordings", len(recording_ids)) - len(recording_ids),
                ),
                "original_payload_bytes": stats["original_payload_bytes"],
                "physical_accuracy_validated_by_export": False,
                "sensor_exposure_timing_verified": False,
            }, allow_nan=False, indent=2))
        length = output.tell()
        output.seek(0)
        return output, length
    except Exception:
        output.close()
        raise
