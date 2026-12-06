"""Read-only validation of recovered Windows optics before migration."""

import json
from hashlib import sha256

import cv2 as cv
import numpy as np

from .checkerboard_calibration import (
    MIN_FIT_VIEWS,
    MIN_VALIDATION_VIEWS,
    calibrate_checkerboard,
)
from .real_shot_multiview_calibration import _recording_candidate
from .recording_observations import decode_recorded_luma

MAX_VIEW_DIFFERENCE_PX = 0.25

# OpenCV functions are provided by the native extension.
# pylint: disable=no-member


def _integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _digest(value):
    return (isinstance(value, str) and len(value) == 64
            and all(char in "0123456789abcdef" for char in value))


def _expected_views(candidate):
    indexes, digests = {}, set()
    for purpose, required in (("fit", MIN_FIT_VIEWS), ("validation", MIN_VALIDATION_VIEWS)):
        images = candidate.get(purpose + "_images")
        if not isinstance(images, list) or not required <= len(images) <= 24:
            raise ValueError(f"Missing original {purpose} frame receipts")
        for image in images:
            if not isinstance(image, dict):
                raise ValueError("Invalid original frame receipt")
            index, digest = image.get("index"), image.get("sha256")
            if (
                not _integer(index) or index < 0 or index in indexes
                or not _digest(digest) or digest in digests
            ):
                raise ValueError("Original calibration frames must be distinct and hash-bound")
            indexes[index] = (purpose, digest)
            digests.add(digest)
    return indexes


def _recovered_images(evidence, expected, mode, read_frame):
    frames = evidence.get("frames")
    if not isinstance(frames, list) or len(frames) != len(expected):
        raise ValueError("Calibration image export is incomplete")
    images = {}
    for row in frames:
        if not isinstance(row, dict):
            raise ValueError("Invalid recovered calibration frame row")
        index = row.get("index")
        receipt = expected.get(index) if _integer(index) else None
        name = f"frame-{index}.raw"
        if (receipt != (row.get("use"), row.get("sha256")) or row.get("file") != name
                or index in images):
            raise ValueError("Recovered frame manifest conflicts with the original fit")
        size = row.get("size")
        if not _integer(size) or not 1 <= size <= 1920 * 1200 * 4:
            raise ValueError("Invalid recovered calibration payload length")
        payload = read_frame(name, size)
        if not isinstance(payload, bytes) or len(payload) != size:
            raise ValueError("Invalid recovered calibration payload length")
        if sha256(payload).hexdigest() != receipt[1]:
            raise ValueError("Recovered calibration payload failed SHA-256")
        images[index] = decode_recorded_luma(payload, mode)
    return [
        [images[index] for index, (role, _) in expected.items() if role == purpose]
        for purpose in ("fit", "validation")
    ]


def _equivalent_rays(original, repeated):
    a, b = original.camera_matrix, repeated.camera_matrix
    original_distortion = original.distortion
    if a.shape != (3, 3) or original_distortion.shape != (5,):
        raise ValueError("Recovered camera matrix or distortion has wrong dimensions")
    for parameters in (a, original_distortion):
        if parameters.dtype.kind not in "ifu" or not np.isfinite(parameters).all():
            raise ValueError("Recovered camera matrix or distortion must be finite")
    canonical = [[a[0, 0], 0, a[0, 2]], [0, a[1, 1], a[1, 2]], [0, 0, 1]]
    if a[0, 0] <= 0 or a[1, 1] <= 0 or not np.array_equal(a, canonical):
        raise ValueError("Recovered camera matrix is not canonical")
    width, height = original.image_size
    x, y = np.meshgrid(np.linspace(0, width - 1, 13), np.linspace(0, height - 1, 11))
    pixels = np.column_stack((x.flatten(), y.flatten())).reshape(-1, 1, 2)
    rays1 = cv.undistortPoints(pixels, a.astype(float), original_distortion.astype(float), P=b)
    rays2 = cv.undistortPoints(pixels, b, repeated.distortion, P=b)
    if not np.isfinite(rays1).all() or not np.isfinite(rays2).all():
        raise ValueError("Recovered optics produce invalid projection rays")
    return float(np.max(np.linalg.norm(rays1 - rays2, axis=2)))


def _require_recorder_identity(candidate, source):
    identity = source.get("identity", {})
    if (
        not isinstance(identity, dict)
        or identity.get("opened") != candidate.get("camera_identity")
        or identity.get("selected") != identity.get("opened")
        or identity.get("backend") != "media_foundation"
        or identity.get("status") != "handle_match"
    ):
        raise ValueError("Recovered camera identity does not match the saved fit")
    if (
        source.get("source") not in (None, "native_camera_diagnostic")
        or source.get("id") != candidate.get("recording_id")
        or source.get("mode") != candidate.get("mode")
        or source.get("schema") != "openflight-continuous-v1"
        or source.get("capture_purpose") not in (None, "optics_checkerboard")
    ):
        raise ValueError("Recovered recording does not match the saved original camera fit")



def review_recovered_optics(raw_candidate, evidence, *, active_identity, active_mode, read_frame):
    """Refit the original selected images, without saving state or enabling impact."""
    if not isinstance(raw_candidate, str) or not 1 <= len(raw_candidate) <= 64 * 1024:
        raise ValueError("Expected the original saved calibration candidate")
    candidate = json.loads(raw_candidate)
    if not isinstance(candidate, dict) or not isinstance(evidence, dict):
        raise ValueError("Expected saved optics and their recording provenance")
    if not isinstance(evidence.get("source"), dict):
        raise ValueError("Expected saved optics and their recording provenance")
    if candidate.get("camera_identity") != active_identity or candidate.get("mode") != active_mode:
        raise ValueError("Saved optics do not match the active camera and exact native mode")
    _require_recorder_identity(candidate, evidence["source"])
    board, original = _recording_candidate(raw_candidate, {
        "id": "recovered-optics-review",
        "mode": active_mode,
        "identity": {"opened": active_identity},
    })
    receipts = _expected_views(candidate)
    fit, inspection = _recovered_images(evidence, receipts, active_mode, read_frame)
    repeated = calibrate_checkerboard(board, fit, inspection, max_validation_rms_px=1.0)
    maximum = _equivalent_rays(original, repeated)
    if maximum > MAX_VIEW_DIFFERENCE_PX:
        raise ValueError("Recovered optics disagree with the original calibration images")
    return {
        "schema": "openflight-recovered-optics-review-v1",
        "optics_status": "original_fit_reproduced",
        "original_recording_id": candidate["recording_id"],
        "native_source_tag_present": evidence["source"].get("source") == "native_camera_diagnostic",
        "saved_optics_sha256": sha256(raw_candidate.encode()).hexdigest(),
        "fit_images": len(fit), "validation_images": len(inspection),
        "reproduced_fit_rms_px": repeated.fit_rms_px,
        "max_reproduced_validation_rms_px": max(repeated.validation_rms_px),
        "max_reprojected_ray_difference_px": maximum,
        "physically_validated": False,
        "metric_impact_ready": False,
    }
