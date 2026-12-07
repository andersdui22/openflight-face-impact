"""Loopback camera preparation using the current adapter and ring."""

import json
import math
import os
import re
import sqlite3
import subprocess
import sys
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest
from tempfile import SpooledTemporaryFile, TemporaryDirectory
from threading import Lock
from time import sleep
from zipfile import ZipFile

from flask import Blueprint, current_app, request, send_file

from .continuous_recording_import import MAX_UPLOAD
from .continuous_recording_routes import _ALLOWED, original_recording_upload, recording_action, recording_download
from .offline_recording_routes import _producer_sha
from .offline_session_archive import OfflineSessionArchive

camera_setup_routes = Blueprint("camera_setup", __name__, url_prefix="/api/face-impact/camera-setup")
_lock = Lock()
_managed = None
FIXTURE_ID = "fixture:camera-setup-v1"
_CAPTURE_PAYLOAD_BUDGET = 64 * 1024 * 1024
CAPTURE_PURPOSES = ("diagnostic", "checkerboard", "club_landmarks", "setup_reference", "golf_diagnostic")


class DiagnosticFixture:
    """Monochrome test source for the ordinary Windows adapter."""

    opened_identity = FIXTURE_ID

    def __init__(self, settings):
        import numpy as np

        self.image = np.broadcast_to(np.arange(settings.width, dtype=np.uint8), (settings.height, settings.width))
        self.controls = {}

    def isOpened(self):
        return True

    def set(self, prop, value):
        self.controls[prop] = value
        return True

    def get(self, prop):
        return self.controls.get(prop, 0)

    def read(self):
        sleep(1 / self.controls.get(5, 30))
        return True, self.image

    def release(self):
        pass


def _settings(data):
    from .windows_usb import UsbCameraSettings

    width, height = data.get("width"), data.get("height")
    fps = data.get("fps")
    controls = (data.get("exposure"), data.get("gain"))
    if any(value is not None and (type(value) not in (int, float) or not math.isfinite(value)
                                          or abs(value) > 10000) for value in controls):
        raise ValueError("Invalid camera control values")
    pre, post = data.get("pre_frames", 3), data.get("post_frames", 3)
    pre, post = (value if type(value) is int and 1 <= value <= 512 else 3 for value in (pre, post))
    if data.get("identity") == FIXTURE_ID and (
            (width, height) not in ((320, 200), (640, 400)) or fps not in (30, 60, 120)):
        raise ValueError("Unsupported fixture settings")
    return UsbCameraSettings(width=int(width), height=int(height), requested_fps=float(fps),
                             pre_frames=pre, post_frames=post, driver_exposure=controls[0], driver_gain=controls[1])


def _capture_capacity(settings, pixel_format):
    from .offline_capture_recording import MAX_RECORDING_FRAMES

    pixels = settings.width * settings.height
    native_bytes = {"YUY2": 2 * pixels, "NV12": 3 * pixels // 2, "MJPG": 4 * pixels}.get(pixel_format, 0)
    return min(MAX_RECORDING_FRAMES, _CAPTURE_PAYLOAD_BUDGET // (pixels + native_bytes))


def _recording_window(camera, data):
    if "pre_ms" in data or "post_ms" in data:
        if "pre_frames" in data or "post_frames" in data:
            raise ValueError("Specify the recording window in frames or milliseconds")
        durations = (data.get("pre_ms"), data.get("post_ms"))
        if any(type(value) is not int or not 1 <= value <= 20_000 for value in durations):
            raise ValueError("Enter 1 to 20000 milliseconds on each side of the trigger")
        native = camera.reported_native_mode
        if native is not None:
            denominator = 1000 * native["denominator"]
            pre, post = ((value * native["numerator"] + denominator - 1) // denominator for value in durations)
        else:
            pre, post = (math.ceil(value * camera.settings.requested_fps / 1000) for value in durations)
    else:
        pre = data.get("pre_frames", camera.settings.pre_frames)
        post = data.get("post_frames", camera.settings.post_frames)
    capacity = camera.ring.capture_capacity
    if any(type(value) is not int or value < 1 for value in (pre, post)) or pre + post > capacity:
        raise ValueError(f"This mode supports up to {capacity} total recording frames. Reduce the recording window.")
    return pre, post


def _record(camera, data):
    from .offline_capture_recording import save_offline_capture
    from .windows_usb import diagnostic_timing

    purpose = data.get("purpose", "diagnostic")
    if purpose not in CAPTURE_PURPOSES:
        raise ValueError("Unknown diagnostic capture purpose")
    preview = data.get("preview_state")
    if preview is not None and preview not in ("on", "paused", "off"):
        raise ValueError("Invalid preview state")
    pre, post = _recording_window(camera, data)
    include_anchor = data.get("include_trigger_frame", False)
    if type(include_anchor) is not bool:
        raise ValueError("Invalid trigger frame setting")
    # Manual diagnostics have no observed shot event. The first delivered frame
    # after arming is an explicit application anchor, not a sensor exposure time.
    tail = post + int(include_anchor)
    if pre + tail > camera.ring.capture_capacity:
        raise ValueError("Reduce the recording window to include its trigger frame")
    if not camera.trigger(window=(pre, tail)):
        raise ValueError(f"Wait for {pre} fresh pre-trigger frames before recording")
    capture = camera.ring.wait_for_capture(min(30, 2 + tail / camera.settings.requested_fps))
    if capture is None:
        camera.ring.cancel_capture()
        raise ValueError("No complete post-trigger frame sequence")
    producer = _producer_sha()
    identity = camera.identity_diagnostics
    physical = identity["status"] == "handle_match" and identity["backend"] == "media_foundation"
    if not physical and identity["status"] != "fixture_match":
        raise ValueError("Camera identity continuity was lost; capture cannot be exported")
    combined = SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
    try:
        with TemporaryDirectory() as tmp:
            path = save_offline_capture(Path(tmp), capture, app_sha=producer, source="usb_preview_adapter")
            with ZipFile(combined, "w") as package:
                with path.open("rb") as inner:
                    digest = sha256()
                    for block in iter(lambda: inner.read(1024 * 1024), b""):
                        digest.update(block)
                package.write(path, "capture.zip")
                native = []
                if physical:
                    for index, frame in enumerate(capture.frames):
                        if frame.native_payload is None:
                            raise ValueError("Native frame payload missing")
                        name = f"native/{index:03}.{'jpg' if camera.reported_native_mode['pixel_format'] == 'MJPG' else 'bin'}"
                        exported_hash = sha256(frame.native_payload).hexdigest()
                        received_hash = (frame.driver_sample or {}).get("python_received_sha256")
                        if received_hash is not None and received_hash != exported_hash:
                            raise ValueError("Native payload changed between receipt and export")
                        package.writestr(name, frame.native_payload)
                        native.append({"file": name, "sha256": exported_hash,
                                       "driver_sample": frame.driver_sample,
                                       "host_timestamp_ns": frame.host_timestamp_ns})
                manifest = {
                    "schema_version": 1,
                    "source": "physical_camera_diagnostic" if physical else "synthetic_camera_setup_fixture",
                    "physically_validated": False, "camera_identity": identity["opened"],
                    "capture_timing": diagnostic_timing(tuple((frame.host_timestamp_ns, frame.driver_sample)
                                                               for frame in capture.frames)),
                    "live_diagnostics": camera.native_diagnostics,
                    "exported_frames": len(capture.frames),
                    "preview_state": preview,
                    **({"trigger_frame": {"index": pre, "source": "first_delivery_after_application_trigger"}}
                       if include_anchor else {}),
                    "preview_state_source": "renderer_at_trigger" if preview is not None else None,
                    "unique_native_payloads": len({entry["sha256"] for entry in native}) if physical else None,
                    "adjacent_equal_native_payloads": sum(a["sha256"] == b["sha256"] for a, b in zip(native, native[1:]))
                    if physical else None,
                    "driver_ranges": camera.driver_ranges,
                    "native_frames": native, "native_mode": camera.reported_native_mode,
                    "exposure_mode": camera.reported_exposure_mode,
                    "purpose": purpose, "capture_zip_sha256": digest.hexdigest(),
                    "identity": camera.identity_diagnostics,
                    "delivered_dimensions": [capture.frames[0].image.shape[1], capture.frames[0].image.shape[0]],
                    "host_intervals_ns": [later.host_timestamp_ns - earlier.host_timestamp_ns
                                          for earlier, later in zip(capture.frames, capture.frames[1:])],
                    "observed_host_fps": camera.delivered_fps,
                    "sample_timestamp_source": "media_foundation_stream_sample" if physical else None,
                    "timing_source": "host_arrival_monotonic",
                    "sensor_exposure_timestamp": None,
                    "app_sha": producer, "session_id": capture.session_id, "shot_id": capture.shot_id,
                    "recording_window": {"pre_frames": pre, "post_frames": post,
                                         "requested_ms": [data["pre_ms"], data["post_ms"]] if "pre_ms" in data else None},
                    "requested": asdict(camera.settings), "driver_reported": camera.negotiated,
                    "driver_controls": camera.reported_controls,
                }
                package.writestr("diagnostic.json", json.dumps(manifest, allow_nan=False))
        archive_path = current_app.config.get("OFFLINE_IMPACT_ARCHIVE_PATH")
        if archive_path is not None:
            OfflineSessionArchive(archive_path).save_diagnostic_manifest(manifest)
        byte_count = combined.tell()
        combined.seek(0)
        response = send_file(combined, mimetype="application/zip", as_attachment=True,
                             download_name="face-impact-diagnostic.zip")
        response.content_length = byte_count
        response.headers["X-OpenFlight-Exported-Frames"] = str(len(capture.frames))
        response.headers["Access-Control-Expose-Headers"] = "X-OpenFlight-Exported-Frames"
        return response
    except Exception:
        combined.close()
        raise


camera_setup_routes.add_url_rule("/continuous-download/<token>", view_func=recording_download)


@camera_setup_routes.post("/<action>")
def camera_setup(action):
    from openflight import server

    if (request.remote_addr not in ("127.0.0.1", "::1")
            or request.headers.get("X-OpenFlight-Camera-Setup") != "1"):
        return {"error": "Local camera setup unavailable"}, 403
    origin = request.headers.get("Origin", "")
    if origin not in ("", "null") and not re.fullmatch(r"https?://(?:localhost|127\.0\.0\.1)(?::\d+)?", origin):
        return {"error": "Local camera origin required"}, 403
    if not server.mock_mode:
        return {"error": "Camera setup is available in software test mode"}, 409
    if action == "calibration-rescue-preview":
        from .calibration_rescue_route import calibration_rescue_preview

        if not physical_camera_authorized():
            return {"error": "Calibration backup review requires the portable desktop app"}, 403
        return calibration_rescue_preview(server)
    if action == "club-mesh-preview":
        from .club_mesh_preview_route import club_mesh_preview

        return club_mesh_preview()
    if action == "club-studio-sole-review":
        from .club_studio_sole_route import club_studio_sole_review

        return club_studio_sole_review()
    if action == "continuous-original-import":
        if not physical_camera_authorized():
            return {"error": "Original recording import requires the portable desktop app"}, 403
        if request.mimetype != "application/zip" or not 1 <= (request.content_length or 0) <= MAX_UPLOAD:
            return {"error": "Choose an original OpenFlight ZIP within the supported size"}, 413
        try:
            return original_recording_upload()
        except (ValueError, TypeError, KeyError, OverflowError) as error:
            return {"error": str(error)}, 422
        except OSError:
            return {"error": "Original recording import could not be written. Check local disk space."}, 507
    if action == "continuous-ground-mesh-replay-review":
        from werkzeug.exceptions import HTTPException
        from .club_studio_sole_route import read_studio_mesh_review_upload

        try:
            source, evidence = read_studio_mesh_review_upload(evidence_limit=256 * 1024)
            return recording_action(
                action, None, evidence, physical_authorized=physical_camera_authorized(),
                sole_mesh_source=source,
            )
        except HTTPException as error:
            return {"error": error.description}, error.code
        except (ValueError, TypeError, KeyError, OverflowError) as error:
            return {"error": str(error)}, 422
        except (OSError, sqlite3.Error):
            return {"error": "Original Ground replay evidence could not be read"}, 503
    # This request contains two escaped JSON documents, each separately bounded.
    limit = 256 if action == "club-marker-geometry-review" else 128
    if request.content_length and request.content_length > limit * 1024:
        return {"error": "Camera setup request too large"}, 413
    try:
        return _camera_action(action, server)
    except (ValueError, TypeError, KeyError, RuntimeError) as error:
        return {"error": str(error)}, 422
    except (OSError, sqlite3.Error, subprocess.SubprocessError):
        return {"error": "Camera inventory or diagnostic export unavailable"}, 503


def _camera_action(action, server):
    global _managed  # pylint: disable=global-statement
    from .calibration_club_binding import CalibrationClubBinding, require_calibration_club_binding
    from .calibration_profile import CameraCalibrationProfile
    from .club_face_model import ClubFaceModel, ClubFamily, FaceSurface
    from .calibration_revision import calibration_revision
    from .calibration_revision_status import revision_bound_calibration_status
    from .windows_usb import WindowsUsbCamera
    from .windows_media_foundation import (
        MediaFoundationCamera, announced_modes, is_elp_ir_training_mode, preferred_elp_capture, scan_devices, validated_mode,
    )

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "Expected camera setup JSON"}, 400
    if action == "club-marker-pattern-review":
        from .real_shot_marker_profile import review_marker_reference

        return review_marker_reference(data), 200, {"Cache-Control": "no-store"}
    if action == "club-mesh-scale-review":
        from .club_mesh_scale_review import review_club_mesh_scale

        return review_club_mesh_scale(data)
    if action == "club-studio-face-review":
        from .club_studio_face_review import review_club_studio_face

        return review_club_studio_face(data)
    if action == "ground-measured-sole-review":
        from .recorded_ground_workflow import review_ground_measured_sole_summary

        return review_ground_measured_sole_summary(data), 200, {"Cache-Control": "no-store"}
    if action == "club-studio-registration-review":
        from .club_studio_registration_review import review_club_studio_registration

        return review_club_studio_registration(data)
    if action == "inventory":
        return {"devices": scan_devices() if sys.platform == "win32" else [], "fixture_identity": FIXTURE_ID}
    if action in ("continuous-analyze", "continuous-calibrate", "continuous-setup-reference",
                  "continuous-replay-calibration", "continuous-native-partial-rim-review",
                  "continuous-impact-draft-review", "continuous-ground-board-plane",
                  "continuous-ground-replay-review", "continuous-ground-address-review",
                  "continuous-ground-strike-inputs",
                  "continuous-luma-window",
                  "continuous-impact-review", "multiview-board-annotation", "multiview-marker-calibration",
                  "multiview-marker-anchor-pixels", "multiview-local-dot-centres",
                  "multiview-marker-correspondence", "multiview-marker-bootstrap", "continuous-metric-analytics",
                  "static-camera-pair-review",
                  "history-transfer-preview", "history-transfer-restore",
                  "history-transfer-list", "history-transfer-export", "continuous-live-results-csv",
                  "continuous-live-session-export",
                  "continuous-live-run-diagnostics", "continuous-candidate-review",
                  "continuous-live-diagnostic-bundle"):
        return recording_action(action, None, data, physical_authorized=physical_camera_authorized())
    if action in ("club-marker-geometry-review", "club-marker-geometry-review-status"):
        if not physical_camera_authorized():
            return {"error": "Club marker geometry review requires the portable desktop app"}, 403
        return _marker_geometry_review(action, data)
    with _lock:
        if server.shutdown_cleanup_started or server.camera_capture_runtime is not None:
            return {"error": "Camera setup unavailable during shutdown or another camera owner"}, 409
        current = server.windows_usb_runtime
        if action.startswith("static-reference-"):
            if not physical_camera_authorized() or sys.platform != "win32":
                return {"error": "Native reference capture requires the Windows desktop app"}, 403
            if action == "static-reference-capture" and current is not None:
                return {"error": "Stop camera capture in Camera setup before taking stationary references"}, 409
            return _static_reference_action(action, data)
        preferred = None
        if action == "restore-preferred-elp":
            if not physical_camera_authorized():
                return {"error": "Automatic camera setup requires the portable desktop app"}, 403
            if current is not None:
                return {"state": "already-owned"}
            if sys.platform != "win32":
                return {"state": "not-found"}
            preferred = preferred_elp_capture(scan_devices(), announced_modes)
            if preferred["state"] != "preferred":
                return preferred
            action = "restore-selected"
            data = {
                "identity": preferred["device"]["identity"], "mode": preferred["mode"],
                "activate_physical": True, "exposure_mode": "manual", "apply_proposed_profile": True,
                "exposure": -6, "gain": 100,
            }
        if action == "profile":
            profile = CameraCalibrationProfile.from_json(data.get("profile", ""))
            size = current.delivered_size if current is not None else None
            result = revision_bound_calibration_status(
                profile, expected_revision=data.get("expected_revision"),
                camera_mode_id=None, image_size=size,
            )
            binding_status = "not_supplied"
            if data.get("club_evidence"):
                evidence = json.loads(data["club_evidence"])
                fields = evidence["club"]
                club = ClubFaceModel(**{**fields, "family": ClubFamily(fields["family"]),
                                       "surface": FaceSurface(fields["surface"])})
                binding = CalibrationClubBinding(**evidence["binding"])
                require_calibration_club_binding(binding, profile=profile, club_model=club)
                binding_status = "offline_revision_match"
            return {"profile_revision": calibration_revision(profile), "status": result,
                    "club_binding_status": binding_status}
        if current is not None and current is not _managed:
            return {"error": "Existing camera owner must be stopped by its operator"}, 409
        physical_owner = current is not None and (
            current.reported_native_mode is not None or
            (current.identity_diagnostics["selected"] not in (FIXTURE_ID, None))
        )
        restore = action == "restore-selected"
        physical_request = (action == "modes" or restore or
                            (action == "start" and data.get("identity") != FIXTURE_ID))
        if (physical_request or physical_owner) and action in ("modes", "start", "restore-selected", "stop", "record"):
            if physical_request and not restore:
                _physical_identity(data)
            if not physical_camera_authorized():
                return {"error": "Physical camera controls require the portable desktop app"}, 403
            if restore:
                _physical_identity(data)
        if restore and current is not None:
            return {"source": current.identity_diagnostics["selected"], "already_owned": True}
        if action == "native-controls":
            if not physical_camera_authorized():
                return {"error": "Physical camera controls require the portable desktop app"}, 403
            if not physical_owner:
                raise ValueError("Start a physical Media Foundation camera first")
            return current.change_native_controls(data)
        if action in ("live-setup-reference", "live-club-preview"):
            from .real_shot_setup_reference import live_setup_reference, setup_preview

            if physical_owner and not physical_camera_authorized():
                return {"error": "Physical camera setup requires the portable desktop app"}, 403
            if (current is None or not current.is_running or current.delivery_stale
                    or current.identity_diagnostics["status"] not in ("handle_match", "fixture_match")):
                raise ValueError("Wait for a live preview and hold the club steady")
            frames = current.ring.recent_setup_frames()
            if action == "live-club-preview":
                if data.get("identity") != current.identity_diagnostics["opened"]:
                    return {"error": "Waiting for the selected camera identity"}, 409
                if data.get("mode") != current.reported_native_mode:
                    return {"error": "Waiting for the selected camera mode"}, 409
                if not frames:
                    raise ValueError("Camera is running; waiting for the first image")
                return setup_preview(frames[-1], data), 200, {"Cache-Control": "no-store"}
            return live_setup_reference(frames, data)
        if action in _ALLOWED:
            if physical_owner and not physical_camera_authorized():
                return {"error": "Physical camera controls require the portable desktop app"}, 403
            return recording_action(action, current, data, physical_authorized=physical_camera_authorized())
        if action == "record":
            if current is None:
                raise ValueError("Start the diagnostic fixture first")
            return _record(current, data)
        if action == "modes":
            if data.get("activate_physical") is not True:
                raise ValueError("Enable physical diagnostics before querying native modes")
            if current is not None:
                return {"error": "Stop the current capture before querying native modes"}, 409
            return {"modes": announced_modes(_physical_identity(data))}
        if action == "start" or restore:
            auto_reconnect = restore or data.get("auto_reconnect", False)
            if type(auto_reconnect) is not bool:
                raise ValueError("Invalid automatic reconnect option")
            identity = data.get("identity")
            if identity == FIXTURE_ID:
                if auto_reconnect:
                    raise ValueError("Automatic reconnect requires a saved physical camera")
                settings = _settings(data)
                factory = lambda _identity: DiagnosticFixture(settings)
                pixel_format = None
            else:
                identity = _physical_identity(data)
                if data.get("activate_physical") is not True:
                    raise ValueError("Explicit physical diagnostic activation is required")
                mode = validated_mode(data.get("mode"))
                if any(value is not None and type(value) is not int for value in (data.get("exposure"), data.get("gain"))):
                    raise ValueError("Native driver controls require integers")
                exposure_mode = data.get("exposure_mode", "unchanged")
                if exposure_mode not in ("unchanged", "auto", "manual"):
                    raise ValueError("Invalid exposure mode")
                if exposure_mode == "manual" and data.get("exposure") is None:
                    raise ValueError("Enter a manual exposure value in driver units")
                settings = _settings({**data, "width": mode.width, "height": mode.height,
                                      "fps": mode.numerator / mode.denominator})
                trace_payload = data.get("trace_payload", False)
                if type(trace_payload) is not bool:
                    raise ValueError("Invalid payload trace option")
                def factory(link):
                    camera = MediaFoundationCamera(link, mode, exposure_mode, trace_payload=trace_payload)
                    try:
                        if data.get("apply_proposed_profile") is True:
                            camera.validate_manual_profile(data.get("exposure"), data.get("gain"))
                            if (exposure_mode == "manual" and data.get("exposure") == -6 and data.get("gain") == 100
                                    and is_elp_ir_training_mode(link, mode)
                                    and isinstance(camera.opened_identity, str)
                                    and camera.opened_identity.casefold() == link.casefold()):
                                camera.apply_elp_ir_picture_settings()
                        return camera
                    except Exception:
                        camera.release()
                        raise

                pixel_format = mode.settings()["pixel_format"]
            if current is not None:
                current.stop()
            _managed = WindowsUsbCamera(settings, selected_identity=identity, identity_factory=factory,
                                        diagnostic_capacity=_capture_capacity(settings, pixel_format))
            server.windows_usb_runtime = _managed
            if auto_reconnect:
                _managed.start_reconnecting()
                return {**(preferred or {}), "source": identity, "auto_reconnect": True}
            _managed.start()
            return {"source": identity}
        if action == "stop":
            if current is not None:
                current.stop()
            server.windows_usb_runtime = None
            _managed = None
            return {"stopped": True}
    return {"error": "Unknown camera setup action"}, 404


def _static_reference_action(action, data):
    from .static_reference_capture import StaticReferenceSession

    key = "openflight_static_reference_session"
    session = current_app.extensions.get(key)
    if action == "static-reference-reset":
        if session is not None:
            session.close()
            del current_app.extensions[key]
        return {"reset": True}
    if session is None:
        session = current_app.extensions[key] = StaticReferenceSession()
    if action == "static-reference-status":
        return {"pairs": session.pairs, "cameras": session.cameras, "site": session.site}, 200, {"Cache-Control": "no-store"}
    if action == "static-reference-capture":
        return session.capture(data), 200, {"Cache-Control": "no-store"}
    if action == "static-reference-export":
        return send_file(session.export(), mimetype="application/zip", as_attachment=True,
                         download_name="OpenFlight_Multikamera_Referencer.zip", max_age=0)
    return {"error": "Unknown reference capture action"}, 404


def _marker_geometry_review(action, data):
    from .real_shot_marker_geometry_sidecar import (
        build_review_only_marker_sidecar,
        marker_sidecar_matches_profile,
    )

    profile = data.get("profile")
    binding = {"player_id": data.get("player_id"), "club_id": data.get("club_id")}
    if action == "club-marker-geometry-review-status":
        return {"matches_profile": marker_sidecar_matches_profile(
            data.get("sidecar"), profile, **binding,
        )}
    return {"sidecar": build_review_only_marker_sidecar(
        profile, **binding, candidate_json=data.get("candidate_json"),
        marker_ids_by_reference_index=data.get("marker_ids_by_reference_index"),
    )}


def physical_camera_authorized():
    """Require the desktop main process capability, not a renderer-supplied flag."""
    token = os.environ.get("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "")
    provided = request.headers.get("X-OpenFlight-Physical-Camera", "")
    return (request.remote_addr in ("127.0.0.1", "::1")
            and bool(token) and compare_digest(token.encode(), provided.encode()))


def _physical_identity(data):
    identity = data.get("identity")
    if sys.platform != "win32" or not isinstance(identity, str) or identity.startswith("fixture:") or not identity:
        raise ValueError("Select an advertised Media Foundation device on Windows")
    return identity
