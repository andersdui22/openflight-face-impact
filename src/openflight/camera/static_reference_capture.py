"""Stationary references, isolated from the training capture owners."""

import base64
import hashlib
import json
import math
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import SpooledTemporaryFile, TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import cv2 as cv
import numpy as np

from .windows_media_foundation import (
    MediaFoundationCamera,
    _is_elp_ov9281,
    analysis_raster,
    validated_mode,
)

# pylint: disable=no-member
REFERENCE = {"inner_corners": [9, 6], "nominal_square_mm": 20, "ipad_offset_mm": 0,
             "ball_diameter_mm": 42.67}
SITE_KEYS = ("elp_height_from_floor_mm", "elp_horizontal_distance_to_mat_center_mm")
ROLES = ("elp", "overhead")


def inspect_board(image):
    """Report image usability, not calibration or physical pose validity."""
    low, high = map(int, np.percentile(image[::4, ::4], [1, 99]))
    found, points = cv.findChessboardCornersSB(image, (9, 6))
    corners = points.reshape(-1, 2) if found and points is not None else np.empty((0, 2))
    reasons = []
    contrast = None
    if len(corners) != 54:
        reasons.append("All 54 inner corners must be visible. Flatten glare and keep the full board in view.")
    else:
        x0, y0 = np.floor(corners.min(axis=0)).astype(int)
        x1, y1 = np.ceil(corners.max(axis=0)).astype(int)
        board = image[max(0, y0):y1 + 1, max(0, x0):x1 + 1]
        contrast = float(np.diff(np.percentile(board, [10, 90]))[0])
        if contrast < 20:
            reasons.append("The checkerboard has insufficient local contrast.")
        if x0 < 5 or y0 < 5 or x1 >= image.shape[1] - 5 or y1 >= image.shape[0] - 5:
            reasons.append("The board is too close to an image edge.")
    return {"ok": not reasons, "reasons": reasons, "corners_px": corners.tolist(),
            "raster_luma_percentiles_1_99": [low, high], "board_luma_contrast": contrast}


def validate_cameras(cameras):
    if not isinstance(cameras, dict) or set(cameras) != set(ROLES):
        raise ValueError("Select the ELP and the overhead camera and their exact native modes.")
    prepared = {}
    for role, value in cameras.items():
        identity = value.get("identity") if isinstance(value, dict) else None
        if not isinstance(identity, str) or not re.fullmatch(r"\\\\\?\\[^\x00-\x1f]{1,2040}", identity):
            raise ValueError("Select a physical Media Foundation camera.")
        if _is_elp_ov9281(identity) != (role == "elp"):
            raise ValueError("The primary reference must be the ELP OV9281 and the overhead must be separate.")
        mode = validated_mode(value.get("mode")).settings()
        if role == "elp" and (mode["width"], mode["height"], mode["pixel_format"]) != (640, 480, "NV12"):
            raise ValueError("Select the original ELP 640 × 480 NV12 mode.")
        prepared[role] = {"identity": identity, "mode": mode}
    return prepared


def reference_site(data):
    site = data.get("site", {})
    if not isinstance(site, dict) or set(site) - set(SITE_KEYS):
        raise ValueError("Invalid installation reference values.")
    for value in site.values():
        if type(value) not in (int, float) or not math.isfinite(value) or not 1 <= value <= 100000:
            raise ValueError("Enter positive installation distances in millimetres.")
    return site


def native_still(camera, raw_path, meta_path):
    """One exact native capture; always release the isolated handle."""
    mode = validated_mode(camera["mode"])
    capture = MediaFoundationCamera(camera["identity"], mode, "unchanged", trace_payload=True)
    try:
        if not capture.opened_identity or capture.opened_identity.casefold() != camera["identity"].casefold():
            raise ValueError("The driver opened a different device.")
        for _ in range(5):
            capture.read()
        if capture.sample_metadata.get("discontinuity"):
            raise ValueError("The driver reported a discontinuous frame.")
        Path(raw_path).write_bytes(capture.native_payload)
        receipt = {"identity": capture.opened_identity, "mode": capture.mode_diagnostics(),
                   "sample": capture.sample_metadata, "camera_controls": capture.control_inventory(),
                   "captured_utc_ns": time.time_ns()}
        Path(meta_path).write_text(json.dumps(receipt), encoding="utf-8")
    finally:
        capture.release()


def worker_main():
    job = json.load(sys.stdin)
    native_still(job["camera"], job["raw_path"], job["meta_path"])


def _capture_one(camera):
    with TemporaryDirectory(prefix="openflight-static-native-") as tmp:
        raw = Path(tmp, "frame.bin")
        meta = Path(tmp, "receipt.json")
        entry = (["--static-reference-worker"] if getattr(sys, "frozen", False)
                 else ["-m", __name__])
        subprocess.run(
            [sys.executable, *entry], check=True, capture_output=True, text=True, timeout=12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            input=json.dumps({"camera": camera, "raw_path": str(raw), "meta_path": str(meta)}),
        )
        return raw.read_bytes(), json.loads(meta.read_text(encoding="utf-8"))


def review_capture(camera, capture):
    try:
        raw, meta = capture(camera)
        if (meta["identity"].casefold() != camera["identity"].casefold()
                or meta["mode"] != camera["mode"]):
            raise ValueError("Native capture receipt does not match the selected device and mode.")
        digest = hashlib.sha256(raw).hexdigest()
        if meta["sample"]["python_received_sha256"] != digest or meta["sample"]["discontinuity"] is not False:
            raise ValueError("The native payload could not be verified.")
        image = analysis_raster(raw, validated_mode(meta["mode"]))
    except subprocess.TimeoutExpired:
        return None, {"ok": False, "reasons": ["Camera did not deliver a native frame within 12 seconds."]}
    except subprocess.CalledProcessError:
        return None, {"ok": False, "reasons": ["Camera did not open or deliver the requested native mode."]}
    except (OSError, ValueError, RuntimeError) as error:
        return None, {"ok": False, "reasons": [str(error)]}
    result = {**meta, **inspect_board(image), "sha256": digest, "size_bytes": len(raw)}
    visible = cv.cvtColor(image, cv.COLOR_GRAY2BGR)
    preview_scale = min(1.0, 640 / image.shape[1])
    if preview_scale != 1.0:
        visible = cv.resize(visible, (640, round(image.shape[0] * preview_scale)), interpolation=cv.INTER_AREA)
    for x, y in result["corners_px"]:
        cv.circle(visible, (round(x * preview_scale), round(y * preview_scale)), 2, (0, 220, 0), -1)
    ok, encoded = cv.imencode(".jpg", visible)
    if ok:
        result["preview"] = "data:image/jpeg;base64," + base64.b64encode(encoded).decode("ascii")
    return raw, result


def acquire(cameras, roles, strategy, capture):
    def take(role):
        return review_capture(cameras[role], capture)

    if len(roles) == 1:
        return "single_side_retake", {roles[0]: take(roles[0])}
    if strategy != "sequential":
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = dict(zip(roles, pool.map(take, roles)))
        if all(raw is not None for raw, _ in result.values()):
            return "parallel_independent_handles", result
    return "sequential", {role: take(role) for role in roles}


class StaticReferenceSession:
    """Bounded temporary storage for one desktop backend instance."""

    def __init__(self):
        self._directory = TemporaryDirectory(prefix="openflight-reference-pairs-")
        self.pairs = {}
        self.cameras = None
        self.site = {}

    def close(self):
        self._directory.cleanup()

    def capture(self, data, capture=_capture_one):
        cameras = validate_cameras(data.get("cameras"))
        site = reference_site(data)
        existing = data.get("reference_id")
        role = data.get("role")
        strategy = data.get("strategy", "automatic")
        preview = data.get("preview", False)
        if strategy not in ("automatic", "sequential") or type(preview) is not bool:
            raise ValueError("Invalid reference capture mode.")
        if self.cameras is not None and (self.cameras != cameras or self.site != site):
            raise ValueError("Export the current references before starting a new set with different cameras or installation measurements.")
        if role is not None and (role not in ROLES or existing is None):
            raise ValueError("Select an existing reference and its failed camera.")
        if existing is not None and (not isinstance(existing, str) or existing not in self.pairs):
            raise ValueError("Reference ID was not found in this session.")
        if not preview and existing is None and len(self.pairs) >= 24:
            raise ValueError("Export this set of 24 references before starting a new set.")
        if not preview and data.get("stationary_confirmed") is not True:
            raise ValueError("Confirm that the iPad stays still until both cameras finish.")
        if role and self.pairs[existing]["frames"][role]["ok"]:
            raise ValueError("Use pair retake if the board moved or to replace a passing frame.")
        ref = existing or f"REF-{len(self.pairs)+1:03}"
        method, results = acquire(cameras, (role,) if role else ROLES, strategy, capture)
        frames = {name: result for name, (_, result) in results.items()}
        if preview:
            return {"capture_method": method, "frames": frames}
        self.cameras = cameras
        self.site = site
        pair = self.pairs.get(ref, {"frames": {}, "attempts": []})
        pair["attempts"].append({"method": method, "roles": list(results)})
        for name, (payload, result) in results.items():
            path = Path(self._directory.name, f"{ref}_{name}.bin")
            if payload is not None:
                path.write_bytes(payload)
                result["file"] = path.name
            else:
                path.unlink(missing_ok=True)
            pair["frames"][name] = result
        self.pairs[ref] = pair
        return {"reference_id": ref, **pair}

    def export(self):
        if not self.pairs:
            raise ValueError("Capture at least one pair before exporting.")
        out = SpooledTemporaryFile(max_size=4 * 1024 * 1024)
        references = []
        with ZipFile(out, "w", ZIP_DEFLATED, compresslevel=3) as archive:
            for ref, pair in self.pairs.items():
                frames = {name: {k: v for k, v in row.items() if k != "preview"}
                          for name, row in pair["frames"].items()}
                for row in frames.values():
                    if "file" in row:
                        archive.write(Path(self._directory.name, row["file"]), row["file"])
                references.append({"reference_id": ref, "frames": frames, "attempts": pair["attempts"]})
            archive.writestr("references.json", json.dumps({
                "schema": "openflight/static-reference-pairs/v1", "reference_values": {**REFERENCE, **self.site},
                "cameras": self.cameras, "references": references, "exposure_sync_verified": False,
                "physical_calibration_verified": False, "stationary_object_operator_attestation": True,
                "axes_and_orientation_match_verified": False,
            }, indent=2))
        out.seek(0)
        return out


if __name__ == "__main__":
    worker_main()
