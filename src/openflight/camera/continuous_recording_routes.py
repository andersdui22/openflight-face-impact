"""Local replay and export for the diagnostic recording sidecars."""

import io
import json
import re
import shutil
import sqlite3
import time
from base64 import b64decode
from contextlib import ExitStack
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryFile
from threading import Lock
from zipfile import ZipFile

from flask import Response, current_app, request, send_file

from .continuous_recording import (
    CHECKERBOARD_PURPOSE,
    LIVE_DIAGNOSTIC_PURPOSE,
    RESERVE_BYTES,
    ContinuousRecording,
    open_recording,
    read_live_candidate_review,
    read_payload,
    review_live_candidate,
    shot_metadata,
)
from .continuous_recording_import import IMPORTED_RECORDING_SOURCE, import_original_recording
from .offline_recording_routes import _producer_sha

_ALLOWED = ("continuous-start", "continuous-stop", "continuous-status", "continuous-list",
            "continuous-open", "continuous-frame", "continuous-export", "continuous-analyze",
            "continuous-calibrate", "continuous-setup-reference", "continuous-impact-review",
            "continuous-ground-replay-review", "continuous-ground-board-plane", "continuous-rim-review", "continuous-optical-edge-review", "continuous-impact-draft-review",
            "multiview-board-annotation", "multiview-suggest-views",
            "multiview-marker-anchor-pixels", "multiview-local-dot-centres",
            "multiview-face-landmarks", "multiview-face-surface", "multiview-face-fit-proposal",
            "multiview-marker-calibration", "multiview-marker-correspondence",
            "multiview-marker-bootstrap", "static-camera-pair-review",
            "static-camera-board-frame", "static-camera-board-clips", "continuous-metric-history",
            "continuous-outcome-history", "continuous-exclude-outcome",
            "live-metric-profile-review", "continuous-live-start", "continuous-live-status",
            "continuous-live-stop", "continuous-live-next-club")
_job = None
_live = None
_exports = {}
_export_lock = Lock()
_analysis_lock = Lock()
_original_import_lock = Lock()
_candidate_review_lock = Lock()
_analytics_lock = Lock()


def _root():
    archive = current_app.config.get("OFFLINE_IMPACT_ARCHIVE_PATH")
    if archive is None:
        raise ValueError("Camera recording storage is not configured")
    return Path(archive).with_suffix(".recordings")


def original_recording_upload():
    if not _original_import_lock.acquire(blocking=False):
        return {"error": "Another original recording import is already running"}, 409
    try:
        if any(job is not None and not job.finished.is_set() for job in (_job, _live)):
            return {"error": "Stop recording before importing original footage"}, 409
        result = import_original_recording(_root(), request.stream, request.content_length)
        return result, 201, {"Cache-Control": "no-store"}
    finally:
        _original_import_lock.release()


def _select(root, recording_id):
    if not isinstance(recording_id, str) or not re.fullmatch(r"[a-f0-9]{32}", recording_id):
        raise ValueError("Invalid recording ID")
    if _job is not None and _job.path.name == recording_id and not _job.finished.is_set():
        raise ValueError("Wait for the recording to finish")
    path = root / recording_id
    if not (path / "recording.json").is_file():
        raise ValueError("Recording not found")
    return path


@lru_cache(maxsize=3)
def _load_index(path):
    # A recording reaches replay only after finalization or after recovery on restart.
    return open_recording(path)


def _recording_config(camera):
    if camera is None or not camera.is_running or camera.delivered_size is None:
        raise ValueError("Start the camera and wait for preview delivery before recording")
    width, height = camera.delivered_size
    native = camera.reported_native_mode
    fps = camera.settings.requested_fps
    if native is None and camera.identity_diagnostics["status"] != "fixture_match":
        raise ValueError("Native camera mode is unknown")
    mode = native or {"width": width, "height": height, "pixel_format": "GRAY8"}
    size = {"GRAY8": width * height, "NV12": width * height * 3 // 2, "YUY2": width * height * 2,
            "MJPG": width * height * 4}[mode["pixel_format"]]
    return {
        "mode": mode, "identity": camera.identity_diagnostics, "app_sha": _producer_sha(),
        "camera_session_id": camera.ring.session_id, "driver_controls": camera.reported_controls,
        "requested_fps": fps, "exposure_mode": getattr(camera, "reported_exposure_mode", None),
        "source": "native_camera_diagnostic" if native else "synthetic_camera_setup_fixture",
    }, size, fps


def _matching_profile(manifest, club_profile):
    if club_profile is None:
        return None
    from .real_shot_marker_profile import marker_profile

    mode = manifest["mode"]
    identity = manifest.get("identity", {}).get("opened")
    if (not isinstance(club_profile, dict) or not identity
            or identity != club_profile.get("camera_identity")
            or mode != club_profile.get("mode")):
        raise ValueError("Club profile needs the same camera and native mode as the recording")
    validated_profile = marker_profile(club_profile, (mode["width"], mode["height"]))
    if club_profile.get("calibration_json") is not None:
        from .real_shot_calibration import club_candidate_metadata

        validated_profile["calibration"] = club_candidate_metadata(
            club_profile["calibration_json"], identity, mode,
            len(validated_profile["reference_px"]),
        )
    return validated_profile


def _live_club_label(selection, profile, ids):
    if profile is not None:
        return profile["club"]
    label = selection.get("club_label")
    if label is None:
        return None
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 80 or not ids["club_id"]:
        raise ValueError("An uncalibrated club needs a name and a club identity")
    if ids["calibration_id"] is not None:
        raise ValueError("An uncalibrated club cannot supply a calibration identity")
    return label.strip()


def _live_profile_configuration(metadata, data):
    ids = {key: data.get(key) for key in ("player_id", "club_id", "calibration_id")}
    if any(value is not None and (not isinstance(value, str) or not 1 <= len(value) <= 128)
           for value in ids.values()):
        raise ValueError("Invalid live player, club or calibration identity")
    profile = _matching_profile(metadata, data.get("club_profile"))
    if profile is not None and ids["club_id"] is None:
        raise ValueError("Select the active club identity for live shot registration")
    metric_profile = metric_profile_error = None
    raw_profile = data.get("club_profile") or {}
    if raw_profile.get("live_metric_setup") is not None and ids["player_id"] is not None:
        from .real_shot_live_metric_profile import prepare_live_metric_profile

        try:
            metric_profile = prepare_live_metric_profile(
                metadata, raw_profile, raw_profile["live_metric_setup"],
            )
        except ValueError as error:
            metric_profile_error = str(error)
    return ids, profile, metric_profile, metric_profile_error


def _live_recording_action(action, camera, data, *, physical_authorized):
    from .continuous_recording import LiveWindowRetention
    from .live_shot_recording import LiveClubChange, LiveShotRecording
    from .offline_session_archive import OfflineSessionArchive

    global _live  # pylint: disable=global-statement
    if (_live and _live.metadata["source"] == "native_camera_diagnostic" and not physical_authorized):
        return {"error": "Native recording access requires the portable desktop app"}, 403
    if action == "live-metric-profile-review":
        from .real_shot_live_metric_profile import (
            prepare_live_metric_profile,
            suggest_live_reference_binding,
        )

        metadata, _, _ = _recording_config(camera)
        if metadata["source"] == "native_camera_diagnostic" and not physical_authorized:
            return {"error": "Native calibration review requires the portable desktop app"}, 403
        suggest = data.get("suggest_reference_binding", False)
        if type(suggest) is not bool:
            raise ValueError("Invalid reference suggestion option")
        if suggest:
            if any(job is not None and not job.finished.is_set() for job in (_job, _live)):
                raise ValueError("Stop recording or automatic shots before suggesting reference identities")
            return suggest_live_reference_binding(
                metadata, data.get("club_profile"), data.get("setup"),
                reference_anchors=data.get("reference_anchors", ()),
            )
        if "reference_anchors" in data:
            raise ValueError("Known anchors are only used when suggesting reference identities")
        prepared = prepare_live_metric_profile(metadata, data.get("club_profile"), data.get("setup"))
        return {
            "revision": prepared.revision, "reference_fit_rms_px": prepared.reference_fit_rms_px,
            "physically_validated": False,
        }
    if action == "continuous-live-start":
        if _original_import_lock.locked():
            return {"error": "Wait for the original recording import to finish"}, 409
        if any(job is not None and not job.finished.is_set() for job in (_job, _live)):
            raise ValueError("A recording mode is already active")
        metadata, size, _ = _recording_config(camera)
        if metadata["source"] == "native_camera_diagnostic" and not physical_authorized:
            return {"error": "Native recording access requires the portable desktop app"}, 403
        ids, profile, metric_profile, metric_profile_error = _live_profile_configuration(metadata, data)
        archive = OfflineSessionArchive(Path(current_app.config["OFFLINE_IMPACT_ARCHIVE_PATH"]))
        observation = {
            "threshold": data.get("threshold"), "minimum_area": data.get("minimum_area"),
            "marker_threshold": data.get("marker_threshold", 200), "club_profile": profile,
            "metric_profile": metric_profile, "metric_profile_error": metric_profile_error,
        }
        player_label = data.get("player_label")
        if not isinstance(player_label, str) or not 1 <= len(player_label.strip()) <= 80:
            player_label = ids["player_id"]
        live_metadata = {**metadata, **ids, "player_label": player_label,
                         "club_label": _live_club_label(data, profile, ids)}
        limit = data.get("retention_limit_mib")
        diagnostic_limit = data.get("diagnostic_limit_mib")
        if (limit is not None or diagnostic_limit is not None) and not physical_authorized:
            return {"error": "Automatic original clips require the portable desktop app"}, 403
        retention = LiveWindowRetention(_root(), limit, size) if limit is not None else None
        diagnostic = LiveWindowRetention(_root(), diagnostic_limit, size) if diagnostic_limit is not None else None
        _live = LiveShotRecording(
            live_metadata, size, observation=observation,
            capture_window=data.get("capture_window"),
            retain_window=retention.save if retention else None,
            retain_diagnostic=diagnostic.save_diagnostic if diagnostic else None,
            save_result=lambda evidence, provenance: archive.save(evidence, provenance, kind="real_live"),
        )
        camera.continuous_recording = _live
    elif action == "continuous-live-next-club":
        if not _live or _live.stopped.is_set() or data.get("run_id") != _live.run_id:
            return {"error": "Select a club for the current automatic registration run"}, 409
        metadata, _, _ = _recording_config(camera)
        if (
            camera.continuous_recording is not _live
            or metadata["camera_session_id"] != _live.metadata["camera_session_id"]
            or metadata["mode"] != _live.metadata["mode"]
            or metadata["identity"]["opened"] != _live.metadata["identity"]["opened"]
        ):
            return {"error": "The original live camera is no longer active"}, 409
        if data.get("player_id") != _live.metadata["player_id"]:
            return {"error": "Stop automatic registration before selecting a different player"}, 409
        ids, profile, metric_profile, metric_profile_error = _live_profile_configuration(metadata, data)
        club_label = _live_club_label(data, profile, ids)
        if club_label is None or ids["club_id"] is None:
            raise ValueError("Select a named club for the next ball address")
        _live.queue_club_change(LiveClubChange(
            ids["club_id"], ids["calibration_id"], profile, metric_profile, metric_profile_error, club_label,
        ))
    elif action == "continuous-live-stop" and _live and not _live.finished.is_set():
        _live.stop()
    state = _live.status() if _live else None
    if state is not None and "latest_shot" in state:
        from .real_shot_metric_history import latest_eligible_live_impact

        archive = OfflineSessionArchive(Path(current_app.config["OFFLINE_IMPACT_ARCHIVE_PATH"]))
        state["latest_eligible_shot"] = latest_eligible_live_impact(archive, state["latest_shot"])
    return {"live": state}


def _metric_analytics(data, *, physical_authorized):
    from .offline_session_archive import OfflineSessionArchive
    from .real_shot_metric_analytics import metric_archive_analytics

    if not physical_authorized:
        return {"error": "Metric analytics requires the portable desktop app"}, 403
    if set(data) - {"filters"}:
        raise ValueError("Metric analytics accepts history filters only")
    if not _analytics_lock.acquire(blocking=False):
        return {"error": "A metric analytics calculation is already running"}, 409
    try:
        archive = OfflineSessionArchive(current_app.config["OFFLINE_IMPACT_ARCHIVE_PATH"])
        return metric_archive_analytics(archive, data.get("filters"))
    finally:
        _analytics_lock.release()


def _history_transfer(action, data, *, physical_authorized):
    from .offline_session_archive import OfflineSessionArchive
    from .real_shot_history_transfer import (
        export_live_history,
        list_imported_history,
        review_live_history,
    )

    if not physical_authorized:
        return {"error": "History transfer requires the portable desktop app"}, 403
    archive = OfflineSessionArchive(current_app.config["OFFLINE_IMPACT_ARCHIVE_PATH"])
    if action == "history-transfer-export":
        return export_live_history(archive, data.get("filters"))
    if action == "history-transfer-list":
        return list_imported_history(archive, data.get("offset", 0))
    restoring = action == "history-transfer-restore"
    return review_live_history(archive, data.get("backup"), commit=restoring,
                               expected=data.get("preview_sha256"))


def _ground_recordings_review(root, action, data, *, physical_authorized, sole_mesh_source=None):
    from .recorded_ground_workflow import (
        ground_address_source_ids,
        ground_replay_source_ids,
        review_ground_recordings,
        review_ground_stationary_address,
    )

    address_only = action == "continuous-ground-address-review"
    source_ids = (ground_address_source_ids if address_only else ground_replay_source_ids)(data)
    sources = []
    for recording_id in source_ids:
        path = _select(root, recording_id)
        manifest = _load_index(path)
        if manifest["source"] == "native_camera_diagnostic" and not physical_authorized:
            return {"error": "Native recording access requires the portable desktop app"}, 403
        sources.append((path, manifest))
    if not _analysis_lock.acquire(blocking=False):
        return {"error": "A recording analysis is already running"}, 409
    try:
        with ExitStack() as stack:
            opened = [
                (stack.enter_context((path / "frames.bin").open("rb")), manifest)
                for path, manifest in sources
            ]
            inputs = {"board_source": opened[0], "address_source": opened[1]}
            if address_only:
                result = review_ground_stationary_address(data, **inputs)
            else:
                result = review_ground_recordings(
                    data, **inputs, strike_source=opened[2], sole_mesh_source=sole_mesh_source,
                )
            return result, 200, {"Cache-Control": "no-store"}
    finally:
        _analysis_lock.release()


def _static_camera_recordings_review(root, data):
    from .static_camera_recording_review import review_static_recording_pair

    if not _analysis_lock.acquire(blocking=False):
        return {"error": "A recording analysis is already running"}, 409
    try:
        ids = data.get("id"), data.get("secondary_id")
        if ids[0] == ids[1]:
            raise ValueError("Select two distinct checkerboard recordings")
        with ExitStack() as stack:
            sources = {}

            def load(recording_id):
                path = _select(root, recording_id)
                if path not in sources:
                    sources[path] = (stack.enter_context((path / "frames.bin").open("rb")),
                                     _load_index(path))
                return sources[path]

            primary, secondary = (load(recording_id) for recording_id in ids)
            return (review_static_recording_pair(primary, secondary, data, load=load),
                    200, {"Cache-Control": "no-store"})
    finally:
        _analysis_lock.release()


def recording_action(action, camera, data, *, physical_authorized, sole_mesh_source=None):
    global _job  # pylint: disable=global-statement
    root = _root()
    if action == "continuous-candidate-review":
        if not physical_authorized:
            return {"error": "Reviewing candidate diagnostics requires the portable desktop app"}, 403
        path = _select(root, data.get("id"))
        if _load_index(path).get("capture_purpose") != LIVE_DIAGNOSTIC_PURPOSE:
            raise ValueError("Select an original candidate diagnostic recording")
        with _candidate_review_lock:
            review = review_live_candidate(path, data.get("classification"))
        return {"candidate_review": review}, 200, {"Cache-Control": "no-store"}
    if action == "continuous-live-run-diagnostics":
        if not physical_authorized:
            return {"error": "Exporting run diagnostics requires the portable desktop app"}, 403
        current = _live
        if current is None or data.get("run_id") != current.run_id:
            return {"error": "The requested automatic run is no longer available"}, 409
        return current.diagnostics(), 200, {"Cache-Control": "no-store"}
    if action == "continuous-live-diagnostic-bundle":
        if not physical_authorized:
            return {"error": "Exporting run evidence requires the portable desktop app"}, 403
        current = _live
        if current is None or data.get("run_id") != current.run_id:
            return {"error": "The requested automatic run is no longer available"}, 409
        include = data.get("include_originals", False)
        include_results = data.get("include_session_results", False)
        if type(include) is not bool or type(include_results) is not bool:
            raise ValueError("Choose whether to export retained originals and saved run results")
        report, recordings = current.diagnostic_export_snapshot(include)
        archive_path = None
        if include_results:
            metadata = current.metadata
            report = {
                **report, "camera_session_id": metadata["camera_session_id"],
                "camera_settings": {
                    key: metadata.get(key) for key in ("requested_fps", "driver_controls", "exposure_mode")
                },
            }
            archive_path = Path(current_app.config["OFFLINE_IMPACT_ARCHIVE_PATH"])
        return _issue_export_ticket("run-diagnostics", (root, report, recordings, archive_path, include), None)
    if action == "continuous-live-session-export":
        from .live_result_csv import selected_live_rows
        from .offline_session_archive import OfflineSessionArchive

        if not physical_authorized:
            return {"error": "Exporting session evidence requires the portable desktop app"}, 403
        include = data.get("include_originals", False)
        if type(include) is not bool:
            raise ValueError("Choose whether to export retained originals")
        selection = {key: value for key, value in data.items() if key != "include_originals"}
        archive_path = Path(current_app.config["OFFLINE_IMPACT_ARCHIVE_PATH"])
        selected_live_rows(OfflineSessionArchive(archive_path), selection)
        return _issue_export_ticket("session", (archive_path, root, selection, include), None)
    if action == "continuous-live-results-csv":
        from .live_result_csv import live_result_csv
        from .offline_session_archive import OfflineSessionArchive

        if not physical_authorized:
            return {"error": "Exporting automatic-shot results requires the portable desktop app"}, 403
        archive = OfflineSessionArchive(Path(current_app.config["OFFLINE_IMPACT_ARCHIVE_PATH"]))
        session, output = live_result_csv(archive, data)
        return Response(output, mimetype="text/csv", headers={
            "Content-Disposition": f'attachment; filename="openflight-results-{session}.csv"',
            "Cache-Control": "no-store",
        })
    if action in ("history-transfer-preview", "history-transfer-restore",
                  "history-transfer-list", "history-transfer-export"):
        return _history_transfer(action, data, physical_authorized=physical_authorized)
    if action == "continuous-metric-analytics":
        return _metric_analytics(data, physical_authorized=physical_authorized)
    if action == "live-metric-profile-review" or action.startswith("continuous-live-"):
        return _live_recording_action(action, camera, data, physical_authorized=physical_authorized)
    if action == "continuous-status":
        status = _job.status() if _job else None
        if status is not None:
            status["observed_fps"] = camera.delivered_fps if camera is not None else None
        return {"recording": status}
    if action == "continuous-list":
        return {"recordings": [
            file.parent.name for file in sorted(root.glob("*/recording.json"), key=lambda file: file.stat().st_mtime,
                                               reverse=True)[:100]
        ]}
    if action == "continuous-start":
        if _original_import_lock.locked():
            return {"error": "Wait for the original recording import to finish"}, 409
        if any(job is not None and not job.finished.is_set() for job in (_job, _live)):
            raise ValueError("A recording mode is already active")
        seconds, countdown = data.get("seconds"), data.get("countdown", 0)
        if type(seconds) is not int or type(countdown) is not int:
            raise ValueError("Use integer seconds and countdown")
        metadata, size, fps = _recording_config(camera)
        _job = ContinuousRecording(root, metadata, seconds, countdown, size, fps, purpose=data.get("purpose"))
        camera.continuous_recording = _job
        return _job.status()
    if action == "continuous-stop":
        if _job and not _job.finished.is_set():
            _job.stop()
        return {"recording": _job.status() if _job else None}
    if action in ("continuous-metric-history", "continuous-outcome-history", "continuous-exclude-outcome"):
        from .offline_session_archive import OfflineSessionArchive
        from .real_shot_metric_history import recent_live_outcomes, recent_metric_reviews

        if not physical_authorized:
            return {"error": "Metric history requires the portable desktop app"}, 403
        archive = OfflineSessionArchive(current_app.config["OFFLINE_IMPACT_ARCHIVE_PATH"])
        if action == "continuous-exclude-outcome":
            return {"updated": archive.exclude_false_live_registration(
                data.get("session_id"), data.get("shot_id"), restore=data.get("restore", False),
            )}
        if action == "continuous-outcome-history":
            return recent_live_outcomes(
                archive, data.get("offset", 0), data.get("filters"), excluded=data.get("excluded", False),
            )
        return recent_metric_reviews(archive, data.get("offset", 0), data.get("filters"))
    if action in ("continuous-ground-replay-review", "continuous-ground-address-review",
                  "continuous-ground-mesh-replay-review"):
        return _ground_recordings_review(
            root, action, data, physical_authorized=physical_authorized, sole_mesh_source=sole_mesh_source,
        )
    if action == "static-camera-board-clips":
        from .static_camera_recording_review import list_static_board_clips

        if not physical_authorized:
            return {"error": "Native static camera review requires the portable desktop app"}, 403
        return list_static_board_clips(root, data), 200, {"Cache-Control": "no-store"}
    if action == "static-camera-pair-review":
        if not physical_authorized:
            return {"error": "Native static camera review requires the portable desktop app"}, 403
        return _static_camera_recordings_review(root, data)
    named_view_reuse = action == "multiview-suggest-views" and "named_club_review" in data
    if (
        action in ("multiview-face-landmarks", "multiview-face-surface", "multiview-face-fit-proposal")
        or named_view_reuse
    ) and not physical_authorized:
        return {"error": "Face landmark review requires the portable desktop app"}, 403
    path = _select(root, data.get("id"))
    manifest = _load_index(path)
    if manifest["source"] in ("native_camera_diagnostic", IMPORTED_RECORDING_SOURCE) and not physical_authorized:
        return {"error": "Native recording access requires the portable desktop app"}, 403
    if manifest["source"] == IMPORTED_RECORDING_SOURCE and action not in (
        "continuous-open", "continuous-luma-window", "continuous-analyze", "continuous-frame", "continuous-export",
    ):
        raise ValueError("Imported originals are for Replay and image diagnostics, not the live calibration workflow")
    if manifest.get("capture_purpose") == LIVE_DIAGNOSTIC_PURPOSE:
        if not physical_authorized:
            return {"error": "Native diagnostic access requires the portable desktop app"}, 403
        if action not in (
            "continuous-open", "continuous-luma-window", "continuous-analyze", "continuous-frame", "continuous-export",
        ):
            raise ValueError("Candidate diagnostics are for Replay and export, not physical measurement or calibration")
    if manifest.get("capture_purpose") == CHECKERBOARD_PURPOSE and action in (
        "continuous-analyze", "continuous-impact-review", "continuous-impact-draft-review",
    ):
        raise ValueError("The sampled checkerboard clip is for optics calibration, not impact analysis")
    if action == "continuous-open":
        if manifest.get("capture_purpose") == LIVE_DIAGNOSTIC_PURPOSE:
            return {**manifest, "candidate_review": read_live_candidate_review(path)}
        return manifest
    if action == "static-camera-board-frame":
        from .static_camera_recording_review import suggest_static_board_frame

        if not physical_authorized:
            return {"error": "Native static camera review requires the portable desktop app"}, 403
        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                return suggest_static_board_frame(stream, manifest, data), 200, {
                    "Cache-Control": "no-store",
                }
        finally:
            _analysis_lock.release()
    if action == "continuous-native-partial-rim-review":
        from .recorded_native_partial_rim import review_recorded_native_partial_rim

        if not physical_authorized:
            return {"error": "Native optical review requires the portable desktop app"}, 403
        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                return review_recorded_native_partial_rim(stream, manifest, data), 200, {
                    "Cache-Control": "no-store",
                }
        finally:
            _analysis_lock.release()
    if action == "continuous-replay-calibration":
        from .real_shot_live_metric_profile import check_replay_calibration

        return check_replay_calibration(manifest, data.get("club_id"), data.get("club_profile"))
    if action == "continuous-luma-window":
        from .recorded_luma_window import review_recorded_luma_window

        with (path / "frames.bin").open("rb") as stream:
            return review_recorded_luma_window(stream, manifest, data)
    if action == "continuous-setup-reference":
        from .real_shot_setup_reference import setup_reference_from_recording

        with (path / "frames.bin").open("rb") as stream:
            result = setup_reference_from_recording(stream, manifest, data)
        if "profiles" in data:
            from .real_shot_profile_recognition import recognize_profile

            profiles = data["profiles"]
            if not isinstance(profiles, list) or len(profiles) > 24:
                raise ValueError("Select up to 24 compatible profiles for recognition")
            result["recognition"] = recognize_profile(result["reference_px"], profiles)
        return result
    if action == "multiview-suggest-views":
        from .real_shot_checkerboard_selection import suggest_club_annotation_views
        from .real_shot_multiview_calibration import _club_recording_candidate

        if data.get("rigid_board_attachment_confirmed") is not True:
            raise ValueError("Confirm that the checkerboard was rigidly attached to the club")
        prefer_anchor = data.get("prefer_visible_marker_anchor", False)
        if not isinstance(prefer_anchor, bool) or (prefer_anchor and named_view_reuse):
            raise ValueError("A marker anchor hint requires a new marker fitting plan")
        optics = None if named_view_reuse else _club_recording_candidate(data, manifest)
        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                if named_view_reuse:
                    from .recorded_club_surface_review import suggest_named_club_face_views

                    return suggest_named_club_face_views(stream, manifest, data), 200, {
                        "Cache-Control": "no-store",
                    }
                board, calibration = optics
                return suggest_club_annotation_views(
                    stream, manifest, board, calibration=calibration,
                    prefer_visible_marker_anchor=prefer_anchor,
                    repair=data.get("recheck_annotations"),
                    assisted_hashes=data.get("assisted_frame_hashes", ()),
                    replace_index=data.get("replace_annotation_index"),
                )
        finally:
            _analysis_lock.release()
    if action == "multiview-local-dot-centres":
        from .real_shot_recorded_correspondence import suggest_nearby_recorded_dot_centres

        with (path / "frames.bin").open("rb") as stream:
            return suggest_nearby_recorded_dot_centres(stream, manifest, data), 200, {
                "Cache-Control": "no-store",
            }
    if action == "multiview-marker-anchor-pixels":
        from .real_shot_recorded_correspondence import suggest_unlabelled_anchor_pixels

        with (path / "frames.bin").open("rb") as stream:
            return suggest_unlabelled_anchor_pixels(stream, manifest, data), 200, {
                "Cache-Control": "no-store",
            }
    if action == "multiview-board-annotation":
        from .real_shot_board_annotation import assist_recording_board_annotation

        with (path / "frames.bin").open("rb") as stream:
            return assist_recording_board_annotation(stream, manifest, data)
    if action == "multiview-face-fit-proposal":
        from .recorded_surface_landmark_matches import review_recorded_surface_fit_proposal

        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                return review_recorded_surface_fit_proposal(stream, manifest, data), 200, {
                    "Cache-Control": "no-store",
                }
        finally:
            _analysis_lock.release()
    if action in ("multiview-face-landmarks", "multiview-face-surface"):
        from .recorded_club_surface_review import review_recorded_club_surface
        from .recorded_face_datum_landmarks import review_recording_face_datum_landmarks

        review = (review_recorded_club_surface if action == "multiview-face-surface"
                  else review_recording_face_datum_landmarks)
        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                return review(stream, manifest, data), 200, {
                    "Cache-Control": "no-store",
                }
        finally:
            _analysis_lock.release()
    if action == "multiview-marker-calibration":
        from .real_shot_multiview_calibration import fit_recording_multiview_markers

        with (path / "frames.bin").open("rb") as stream:
            return fit_recording_multiview_markers(stream, manifest, data)
    if action in ("multiview-marker-correspondence", "multiview-marker-bootstrap"):
        if action == "multiview-marker-bootstrap":
            from .real_shot_recorded_bootstrap import suggest_recording_marker_bootstrap

            suggest = suggest_recording_marker_bootstrap
        else:
            from .real_shot_recorded_correspondence import suggest_recording_marker_correspondence

            suggest = suggest_recording_marker_correspondence
        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                return suggest(stream, manifest, data)
        finally:
            _analysis_lock.release()
    if action == "continuous-rim-review":
        from .recorded_rim_review import review_recorded_rim_pair

        with (path / "frames.bin").open("rb") as stream:
            return review_recorded_rim_pair(stream, manifest, data)
    if action == "continuous-optical-edge-review":
        from .recorded_optical_edge_review import review_recorded_optical_edges

        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                return review_recorded_optical_edges(stream, manifest, data)
        finally:
            _analysis_lock.release()
    if action == "continuous-ground-strike-inputs":
        from .recorded_ground_workflow import prepare_ground_strike_inputs

        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                result = prepare_ground_strike_inputs(stream, manifest, data)
            return result, 200, {"Cache-Control": "no-store"}
        finally:
            _analysis_lock.release()
    if action == "continuous-ground-board-plane":
        from .recorded_ground_board_plane import (
            review_ground_board_repeatability,
            review_recorded_ground_board_plane,
        )

        operation = data.get("operation", "plane")
        if operation not in ("plane", "repeatability"):
            raise ValueError("Choose a ground-plane review or repeatability check")
        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                if operation == "repeatability":
                    return {
                        **asdict(review_ground_board_repeatability(stream, manifest, data)),
                        "schema": "openflight-ground-board-repeatability-v1",
                        "archived": False,
                    }, 200, {"Cache-Control": "no-store"}
                return {
                    **asdict(review_recorded_ground_board_plane(stream, manifest, data)),
                    "schema": "openflight-ground-board-plane-review-v1",
                    "archived": False,
                }
        finally:
            _analysis_lock.release()
    if action == "continuous-impact-draft-review":
        from .real_shot_contact_evidence_draft import review_recorded_contact_draft

        with (path / "frames.bin").open("rb") as stream:
            result = review_recorded_contact_draft(stream, manifest, data)
        return {**result, "analysis_sha": _producer_sha()}
    if action == "continuous-impact-review":
        from .real_shot_metric_review import review_metric_impact

        result = review_metric_impact(manifest, data.get("evidence"))
        selected = set(result["departure_bracket_indexes"])
        with (path / "frames.bin").open("rb") as stream:
            for entry in manifest["frames"]:
                if entry["index"] in selected:
                    read_payload(stream, entry)
        analysis_sha = _producer_sha()
        selection = data.get("history_profile")
        if selection is None:
            return {**result, "analysis_sha": analysis_sha}
        if not physical_authorized:
            return {"error": "Saving metric history requires the portable desktop app"}, 403
        from .offline_session_archive import OfflineSessionArchive
        from .real_shot_metric_history import save_metric_review

        archive = OfflineSessionArchive(current_app.config["OFFLINE_IMPACT_ARCHIVE_PATH"])
        try:
            saved = save_metric_review(archive, manifest, data["evidence"], {**result, "analysis_sha": analysis_sha}, selection)
        except (sqlite3.Error, OSError):
            return {**result, "analysis_sha": analysis_sha, "history_error": "Metric history write failed."}
        return {**saved, "archived": True}
    if action == "continuous-calibrate":
        from .real_shot_calibration import fit_recording_calibration

        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                return fit_recording_calibration(stream, manifest, data)
        finally:
            _analysis_lock.release()
    if action == "continuous-analyze":
        from .offline_marker_tracking import MarkerTracker, reference_geometry
        from .recording_observations import analyze_recording, compact_report

        center = data.get("original_center_frame")
        if "original_center_frame" in data and (
            data.get("report_zip") is not True
            or type(center) is not int
            or not 0 <= center < len(manifest["frames"])
        ):
            raise ValueError("Choose an existing frame for an analysis ZIP with originals")
        threshold, minimum_area, count = (data.get(key) for key in ("threshold", "minimum_area", "marker_count"))
        if (type(threshold) is not int or not 0 <= threshold <= 254
                or type(minimum_area) is not int or not 25 <= minimum_area <= 100_000
                or type(count) is not int or count not in (3, 4, 5)):
            raise ValueError("Invalid offline observation parameters")
        options = {
            "marker_threshold": data.get("marker_threshold", threshold),
            "marker_min_area": data.get("marker_min_area", 5),
            "marker_max_area": data.get("marker_max_area", 400),
            "weak_threshold": data.get("weak_threshold", 45),
        }
        if (any(type(value) is not int for value in options.values())
                or not 0 <= options["marker_threshold"] <= 254
                or not 0 <= options["weak_threshold"] <= 254
                or not 0 < options["marker_min_area"] <= options["marker_max_area"] <= 4000):
            raise ValueError("Invalid marker extraction parameters")
        profile = _matching_profile(manifest, data.get("club_profile"))
        if profile is not None:
            options["club_profile"] = profile
        reference = data.get("marker_reference")
        if reference is not None:
            if not isinstance(reference, dict) or count != 4:
                raise ValueError("A marker reference requires four expected markers")
            encoded_image = reference.get("image_base64")
            document = reference.get("document")
            if (not isinstance(encoded_image, str) or not 1 <= len(encoded_image) <= 1_400_000
                    or not isinstance(document, dict)):
                raise ValueError("Invalid marker reference bundle")
            image = b64decode(encoded_image, validate=True)
            options["marker_tracker"] = MarkerTracker(reference=reference_geometry(document, image))
        if not _analysis_lock.acquire(blocking=False):
            return {"error": "A recording analysis is already running"}, 409
        try:
            with (path / "frames.bin").open("rb") as stream:
                report = analyze_recording(
                    stream, manifest, threshold, minimum_area, count,
                    include_real_shot_tracking=True, **options,
                )
                report["analysis_sha"] = _producer_sha()
                if data.get("report_zip") is True:
                    return send_file(compact_report(stream, manifest, report, original_center_frame=center),
                                     mimetype="application/zip",
                                     as_attachment=True, download_name=f"face-impact-{manifest['id']}-analysis.zip")
                return report
        finally:
            _analysis_lock.release()
    if action == "continuous-frame":
        from .recording_observations import decode_recorded_luma

        number = data.get("index")
        if type(number) is not int or not 0 <= number < len(manifest["frames"]):
            raise ValueError("Frame index outside recording")
        with (path / "frames.bin").open("rb") as stream:
            payload = read_payload(stream, manifest["frames"][number])
        image = decode_recorded_luma(payload, manifest["mode"])
        import cv2

        view = data.get("view", "raw")
        diagnostic = None
        if view in ("mask", "markers"):
            threshold = data.get("threshold")
            if type(threshold) is not int or not 0 <= threshold <= 254:
                raise ValueError("Threshold must be an integer from 0 to 254")
            if view == "mask":
                _, image = cv2.threshold(image, threshold, 255, cv2.THRESH_BINARY)
                diagnostic = "Offline luminance mask"
            else:
                from .experimental_face_markers import extract_unlabelled_bright_markers

                count = data.get("marker_count")
                if type(count) is not int or count not in (3, 4, 5):
                    raise ValueError("Select three, four or five expected markers")
                annotated = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
                try:
                    observation = extract_unlabelled_bright_markers(image, threshold=threshold, expected_count=count)
                    for x, y in observation.centres_px:
                        cv2.circle(annotated, (round(x), round(y)), 5, (0, 255, 255), 1)
                    diagnostic = f"{count} unlabelled bright candidates"
                except ValueError:
                    diagnostic = "Candidate count or geometry ambiguous"
                image = annotated
        elif view != "raw":
            raise ValueError("Invalid replay visualization")
        ok, png = cv2.imencode(".png", image)
        if not ok:
            raise ValueError("Cannot encode replay image")
        response = send_file(io.BytesIO(png.tobytes()), mimetype="image/png")
        if diagnostic:
            response.headers["X-OpenFlight-Replay-Diagnostic"] = diagnostic
            response.headers["Access-Control-Expose-Headers"] = "X-OpenFlight-Replay-Diagnostic"
        return response
    first = data.get("first", 0)
    last = data.get("last", len(manifest["frames"]) - 1)
    if type(first) is not int or type(last) is not int or not 0 <= first <= last < len(manifest["frames"]):
        raise ValueError("Invalid export frame interval")
    diagnostics = data.get("calibration_diagnostics")
    if diagnostics is not None:
        if action != "continuous-export" or not isinstance(diagnostics, dict):
            raise ValueError("Invalid calibration diagnostic export request")
        diagnostics = json.dumps({
            "schema": "openflight-club-calibration-diagnostic-v1",
            "recording_id": manifest["id"], "producer_sha": _producer_sha(),
            **{key: diagnostics.get(key) for key in (
                "optics_candidate_json", "annotations", "frame_plan", "failure",
                "rigid_board_attachment_confirmed", "assisted_frame_hashes", "before_repair",
                "club_board_square_size_mm",
            )},
        }, allow_nan=False)
        if len(diagnostics.encode()) > 120 * 1024:
            raise ValueError("Calibration annotations are too large for this diagnostic export")
        if first != 0 or last != len(manifest["frames"]) - 1:
            raise ValueError("Calibration diagnostics require the whole original recording")
    return _issue_export_ticket(path, first, last, diagnostics=diagnostics)


def _issue_export_ticket(path, first, last, *, diagnostics=None):
    now = time.monotonic()
    with _export_lock:
        for key in list(_exports):
            if _exports[key][0] <= now:
                del _exports[key]
        if len(_exports) >= 8:
            raise ValueError("Too many pending recording downloads")
        token = token_urlsafe(24)
        _exports[token] = (now + 30, path, first, last, diagnostics)
    return {"download": f"/api/face-impact/camera-setup/continuous-download/{token}"}


def recording_download(token):
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return Response(status=403)
    with _export_lock:
        ticket = _exports.pop(token, None)
    if ticket is None or ticket[0] <= time.monotonic():
        return Response(status=404)
    _, path, first, last, *metadata = ticket
    diagnostics = metadata[0] if metadata else None
    if path == "session":
        from .live_session_bundle import session_bundle
        from .offline_session_archive import OfflineSessionArchive

        archive_path, root, selection, include = first
        try:
            session, output, size = session_bundle(OfflineSessionArchive(archive_path), root, selection, include)
            response = send_file(output, mimetype="application/zip", as_attachment=True,
                                 download_name=f"openflight-session-{session}.zip")
            response.content_length = size
            response.headers["Cache-Control"] = "no-store"
            return response
        except ValueError as error:
            return Response(str(error), status=422)
        except OSError:
            return Response("Unable to write the session ZIP. Check available disk space.", status=507)
    if path == "run-diagnostics":
        from .live_session_bundle import diagnostic_run_bundle
        from .offline_session_archive import OfflineSessionArchive

        root, report, recordings, archive_path, include = first
        try:
            archive = OfflineSessionArchive(archive_path) if archive_path is not None else None
            output, size = diagnostic_run_bundle(root, report, recordings, archive=archive, include_originals=include)
            response = send_file(output, mimetype="application/zip", as_attachment=True,
                                 download_name=f"openflight-run-{report['run_id']}.zip")
            response.content_length = size
            response.headers["Cache-Control"] = "no-store"
            return response
        except ValueError as error:
            return Response(str(error), status=422)
        except OSError:
            return Response("Unable to write the diagnostic ZIP. Check available disk space.", status=507)
    manifest = _load_index(path)
    if manifest.get("capture_purpose") == LIVE_DIAGNOSTIC_PURPOSE:
        manifest = {**manifest, "candidate_review": read_live_candidate_review(path)}
    entries = manifest["frames"][first:last + 1]
    needed = sum(entry["size"] for entry in entries) + RESERVE_BYTES
    if shutil.disk_usage(path).free < needed:
        return Response("Insufficient disk space for recording export", status=507)
    output = TemporaryFile(mode="w+b", dir=path)
    try:
        with ZipFile(output, "w") as archive, (path / "frames.bin").open("rb") as stream:
            for entry in entries:
                name = f"frames/{entry['index']:05}.bin"
                archive.writestr(name, read_payload(stream, entry))
            exported = {
                **manifest, "interval": [first, last],
                "frames": [{**entry, "file": f"frames/{entry['index']:05}.bin"} for entry in entries],
            }
            archive.writestr("recording.json", json.dumps(exported))
            archive.writestr("shot-metadata.json", json.dumps(shot_metadata(exported), indent=2))
            if diagnostics is not None:
                archive.writestr("calibration-diagnostics.json", diagnostics)
        size = output.tell()
        output.seek(0)
        name = f"face-impact-{path.name}-{first}-{last}.zip" if diagnostics is None else (
            f"openflight-calibration-{path.name}.zip"
        )
        response = send_file(output, mimetype="application/zip", as_attachment=True, download_name=name)
        response.content_length = size
        if diagnostics is not None:
            response.headers["Cache-Control"] = "no-store"
        return response
    except (OSError, ValueError):
        output.close()
        return Response("Recording export could not be verified or written", status=422)
