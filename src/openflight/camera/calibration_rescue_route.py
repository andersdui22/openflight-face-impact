"""Review user-selected rescued optics through the local portable app."""

import json
from threading import Lock
from zipfile import BadZipFile

from flask import request
from werkzeug.exceptions import HTTPException

from .calibration_rescue_archive import MAX_RESCUE_BYTES, preview_rescue_zip

_review_lock = Lock()
_MAX_SELECTION_BYTES = 4096
_NO_STORE = {"Cache-Control": "no-store"}


def _current_camera(server):
    camera = server.windows_usb_runtime
    if camera is None or not camera.is_running or camera.delivery_stale:
        return None
    status, mode = camera.identity_diagnostics, camera.reported_native_mode
    identity = status.get("opened")
    if not isinstance(identity, str) or not identity or identity.startswith("fixture:"):
        return None
    if (status.get("selected") != identity or status.get("backend") != "media_foundation"
            or status.get("status") != "handle_match" or not isinstance(mode, dict)
            or camera.delivered_size != (mode.get("width"), mode.get("height"))):
        return None
    return camera, identity, dict(mode)


def _review_upload(server, current):
    if (request.mimetype != "multipart/form-data" or not request.content_length
            or request.content_length > MAX_RESCUE_BYTES + 2 * _MAX_SELECTION_BYTES):
        return {"error": "Choose a bounded OpenFlight calibration backup ZIP"}, 413, _NO_STORE
    if (set(request.files) != {"backup"} or len(request.files.getlist("backup")) != 1
            or set(request.form) - {"selection"} or len(request.form.getlist("selection")) > 1):
        raise ValueError("Supply one calibration backup and optional profile selection")
    raw_selection = request.form.get("selection")
    if raw_selection is not None and len(raw_selection.encode()) > _MAX_SELECTION_BYTES:
        return {"error": "Calibration profile selection is too large"}, 413, _NO_STORE
    selection = json.loads(raw_selection) if raw_selection is not None else None
    if selection is not None and (not isinstance(selection, dict)
                                  or set(selection) != {"profile", "club_id"}):
        raise ValueError("Select only the exported profile and saved club")
    original, identity, mode = current
    source = request.files["backup"].stream
    if not 1 <= source.seek(0, 2) <= MAX_RESCUE_BYTES:
        return {"error": "Choose a bounded OpenFlight calibration backup ZIP"}, 413, _NO_STORE
    source.seek(0)
    result = preview_rescue_zip(
        source, active_identity=identity, active_mode=mode, selection=selection,
    )
    now = _current_camera(server)
    if now is None or now[0] is not original or now[1:] != current[1:]:
        return {"error": "The camera or native mode changed during backup review"}, 409, _NO_STORE
    return result, 200, _NO_STORE


def calibration_rescue_preview(server):
    """Require the actual active opened camera; do not start or modify it."""
    current = _current_camera(server)
    if current is None:
        return (
            {"error": "Connect the original camera in its exact native mode first"}, 409, _NO_STORE,
        )
    if not _review_lock.acquire(blocking=False):  # pylint: disable=consider-using-with
        return {"error": "Another calibration backup is being reviewed"}, 409, _NO_STORE
    try:
        return _review_upload(server, current)
    except HTTPException as error:
        return {"error": error.description}, error.code, _NO_STORE
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        return {"error": str(error)}, 422, _NO_STORE
    except (BadZipFile, OSError, RuntimeError):
        return (
            {"error": "Calibration backup could not be read as an OpenFlight ZIP"}, 422, _NO_STORE,
        )
    finally:
        _review_lock.release()
