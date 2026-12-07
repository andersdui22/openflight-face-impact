"""Produce a read-only static camera candidate from two saved checkerboard clips."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from json import dumps, loads
from re import fullmatch
from typing import BinaryIO

import numpy as np

from .continuous_recording import CHECKERBOARD_PURPOSE, open_recording, read_payload
from .real_shot_board_annotation import assist_recording_board_annotation
from .real_shot_calibration import _board
from .real_shot_live_optical import live_optical_rim
from .real_shot_multiview_calibration import _recording_candidate
from .recording_observations import decode_recorded_luma
from .static_camera_pair_review import (
    StaticBoardImage,
    StaticBoardPair,
    StaticCameraOptics,
    review_static_camera_pair,
)
from .static_two_camera_ball_review import (
    StaticBallDepthLimits,
    StationaryBallView,
    review_static_ball_depth,
)


@dataclass(frozen=True)
class _Source:
    stream: BinaryIO
    manifest: dict
    optics_json: str
    camera: StaticCameraOptics

    def observed_board(self, selection):
        """Redetect the reviewed ordering from the verified original payload."""
        if not isinstance(selection, dict) or set(selection) != {
            "index", "frame_sha256", "orientation_choice",
        }:
            raise ValueError("Choose a frame, its expected SHA-256 and the reviewed corner order")
        observed = assist_recording_board_annotation(self.stream, self.manifest, {
            "index": selection["index"], "optics_candidate_json": self.optics_json,
        })
        if selection["frame_sha256"] != observed["frame_sha256"]:
            raise ValueError("Selected frame hash does not match the saved checkerboard payload")
        choice = selection["orientation_choice"]
        options = observed["board_choices"]
        if (not isinstance(choice, int) or isinstance(choice, bool)
                or not 0 <= choice < len(options)):
            raise ValueError("Select the ordering that starts from the same labelled board corner")
        return StaticBoardImage(
            self.camera.camera_id, self.camera.mode_id, self.camera.calibration_revision,
            tuple(observed["image_size"]), observed["frame_sha256"],
            np.asarray(options[choice]["board_pixels_px"]), observed["original_luma_sha256"],
        )


def _source(stream, manifest, optics_json):
    allowed_sources = {"native_camera_diagnostic", "synthetic_camera_setup_fixture"}
    if (manifest.get("state") != "complete"
            or manifest.get("capture_purpose") != CHECKERBOARD_PURPOSE
            or manifest.get("source") not in allowed_sources):
        raise ValueError("Use a finalized local checkerboard recording for each camera")
    board, optics = _recording_candidate(optics_json, manifest)
    if max(board.rows, board.columns) > 24:
        raise ValueError("at most 24 inner corners per axis are supported in this review")
    revision = sha256(optics_json.encode()).hexdigest()
    mode_id = sha256(dumps(manifest["mode"], sort_keys=True).encode()).hexdigest()
    return _Source(stream, manifest, optics_json, StaticCameraOptics(
        manifest["identity"]["opened"], mode_id, revision, optics,
    )), board


def list_static_board_clips(root, data):
    """List recent finalized candidates for one exact optical binding, without reading pixels."""
    raw = data.get("optics_candidate_json")
    if (set(data) != {"optics_candidate_json"} or not isinstance(raw, str)
            or not 1 <= len(raw) <= 65536):
        raise ValueError("Choose the saved optics candidate for this camera")
    candidate = loads(raw)
    if not isinstance(candidate, dict):
        raise ValueError("Choose the saved optics candidate for this camera")
    mode, identity = candidate.get("mode"), candidate.get("camera_identity")
    if (not isinstance(identity, str) or not identity
            or not isinstance(candidate.get("recording_id"), str)
            or not isinstance(mode, dict) or not {"width", "height"} <= mode.keys()):
        raise ValueError("Choose the saved optics candidate for this camera")
    # Validate the selected calibration even when no saved recordings match it.
    _recording_candidate(raw, {
        "id": None, "mode": mode, "identity": {"opened": identity},
    })
    found = []
    paths = []
    for path in root.glob("*/recording.json"):
        try:
            if fullmatch(r"[a-f0-9]{32}", path.parent.name):
                stat = path.stat()
                if stat.st_size <= 65536:
                    paths.append((stat.st_mtime_ns, path))
        except OSError:
            continue
    for _, path in sorted(paths, reverse=True)[:100]:
        try:
            metadata = loads(path.read_text(encoding="utf-8"))
            if (not isinstance(metadata, dict) or metadata.get("id") != path.parent.name
                    or metadata.get("capture_purpose") != CHECKERBOARD_PURPOSE
                    or metadata.get("source") not in (
                        "native_camera_diagnostic", "synthetic_camera_setup_fixture",
                    )):
                continue
            _recording_candidate(raw, metadata)
            manifest = open_recording(path.parent)
            _source(None, manifest, raw)
            if manifest["frames"]:
                found.append(manifest["id"])
        except (ValueError, KeyError, TypeError, OSError):
            continue
    return {"recordings": found}


def suggest_static_board_frame(stream, manifest, data):
    """Find one visible board in a bounded sample; no axis or pair is confirmed."""
    from .real_shot_checkerboard_selection import _verified_projections  # pylint: disable=import-outside-toplevel,protected-access

    if (set(data) - {"id", "optics_candidate_json", "exclude_frame_indexes"}
            or data.get("id") != manifest.get("id")):
        raise ValueError("Supply only the selected board clip, optics and used frame indexes")
    _, board = _source(stream, manifest, data.get("optics_candidate_json"))
    frames = {row["index"]: row for row in manifest["frames"]}
    excluded = data.get("exclude_frame_indexes", [])
    if not isinstance(excluded, list) or len(excluded) > 48 or not all(
        isinstance(index, int) and not isinstance(index, bool) and index in frames
        for index in excluded
    ):
        raise ValueError("Exclude only known original frame indexes")
    excluded_set = set(excluded)
    eligible = [row for index, row in frames.items() if index not in excluded_set]
    views, _, _, sampled = _verified_projections(
        stream, {**manifest, "frames": eligible}, board, 12, 1,
        excluded=(frames[index] for index in sorted(excluded_set)),
    )
    if not views:
        kind = "different checkerboard pose" if excluded_set else "unused complete checkerboard"
        raise ValueError(f"No {kind} was visible in {sampled} sampled originals")
    found = min(views, key=lambda view: (-view.scale, view.index))
    return {
        "status": "visible_board_hint_requires_review", "recording_id": manifest["id"],
        "index": found.index, "frame_sha256": frames[found.index]["sha256"],
        "sampled_frame_count": sampled, "requires_orientation_confirmation": True,
        "physically_validated": False,
    }


def _observation(selection, default, board, load):
    if not isinstance(selection, dict):
        raise ValueError("Choose a recorded checkerboard frame")
    recording_id = selection.get("recording_id", default.manifest["id"])
    if recording_id == default.manifest["id"]:
        source = default
    else:
        source, actual_board = _source(*load(recording_id), default.optics_json)
        if actual_board != board or source.camera.camera_id != default.camera.camera_id:
            raise ValueError(
                "An alternate clip must match the camera and checkerboard for its side"
            )
    frame = source.observed_board(
        {key: value for key, value in selection.items() if key != "recording_id"},
    )
    return frame, {"recording_id": recording_id, "index": selection["index"]}


def _pairs(raw, sources, boards, load):
    for index, pair in enumerate(raw):
        if not isinstance(pair, dict) or set(pair) != {
            "primary", "secondary", "same_static_board_and_order_confirmed",
        }:
            raise ValueError("Each pair requires a reviewed view from both cameras")
        if pair["same_static_board_and_order_confirmed"] is not True:
            raise ValueError("Confirm that the board stayed still and its corner order matches")
        primary, primary_source = _observation(pair["primary"], sources[0], boards[0], load)
        secondary, secondary_source = _observation(pair["secondary"], sources[1], boards[1], load)
        yield (StaticBoardPair(f"static-pair-{index + 1}", primary, secondary, True),
               {"primary_source": primary_source, "secondary_source": secondary_source})


def _capture_board(boards, data):
    if "board_square_size_mm" not in data:
        if boards[0] != boards[1]:
            raise ValueError("Both optics candidates must describe the same measured checkerboard")
        return boards[0]
    primary, secondary = boards
    if (primary.columns, primary.rows) != (secondary.columns, secondary.rows):
        raise ValueError("Both optics candidates must use the same checkerboard corner dimensions")
    return _board({
        "columns": primary.columns, "rows": primary.rows,
        "square_size_mm": data["board_square_size_mm"],
    })


def review_static_recording_pair(primary, secondary, data, *, load):
    """Solve using only selected, checksum-verified frames and explicit board order."""
    sources, boards = zip(
        _source(*primary, data.get("primary_optics_candidate_json")),
        _source(*secondary, data.get("secondary_optics_candidate_json")), strict=True,
    )
    if sources[0].camera.camera_id == sources[1].camera.camera_id:
        raise ValueError("Use recordings from two distinct camera identities")
    if data.get("measured_pitch_confirmed") is not True:
        raise ValueError("Confirm board pitch was measured at current print or display scale")
    board = _capture_board(boards, data)
    fit, held = data.get("fit_pairs"), data.get("held_out_pairs")
    if (not isinstance(fit, list) or not isinstance(held, list)
            or len(fit) < 3 or len(held) < 2 or len(fit) + len(held) > 16):
        raise ValueError("Use at least three fit and two distinct review pairs, up to 16 total")
    records = tuple(_pairs((*fit, *held), sources, boards, load))
    pairs, provenance = zip(*records, strict=True)
    review = review_static_camera_pair(
        sources[0].camera, sources[1].camera, board, pairs[:len(fit)], pairs[len(fit):],
        measured_pitch_confirmed=True,
        include_fit_sensitivity=data.get("include_fit_sensitivity", False),
    )
    transform = review.secondary_from_primary
    return {
        "schema": "openflight-static-camera-pair-review-v1",
        "coordinate_system": "secondary_optical_from_primary_optical_mm",
        "primary_recording_id": sources[0].manifest["id"],
        "secondary_recording_id": sources[1].manifest["id"],
        "primary_binding": review.primary_binding,
        "secondary_binding": review.secondary_binding,
        "primary_mode": sources[0].manifest["mode"],
        "secondary_mode": sources[1].manifest["mode"],
        "board": asdict(review.board),
        "rotation": transform.rotation.tolist(),
        "translation_mm": transform.translation_mm.tolist(),
        "fit": [asdict(score) | binding for score, binding in
                zip(review.fit, provenance[:len(fit)], strict=True)],
        "held_out": [asdict(score) | binding for score, binding in
                     zip(review.held_out, provenance[len(fit):], strict=True)],
        "evidence_class": "operator_reviewed_static_board_candidate",
        **({"fit_sensitivity": asdict(review.fit_sensitivity)} if review.fit_sensitivity else {}),
        **({"holdout_sensitivity": asdict(review.holdout_sensitivity)}
           if review.holdout_sensitivity else {}),
        "physically_validated": review.physically_validated,
        "exposure_sync_verified": review.exposure_sync_verified,
        "eligible_for_live_impact": review.eligible_for_live_impact,
        **({"stationary_ball_check": _static_ball_check(
            load, sources, review, data["stationary_ball_check"],
        )} if "stationary_ball_check" in data else {}),
    }


def _ball_region_receipt(image, samples):
    # Bind the original luma in the fitted rim's bounding box to its actual
    # location, not the user-selected search center. Two cameras can see
    # similar ideal circles at different positions without reusing pixels.
    x0, y0 = (int(value) for value in np.min(samples, axis=0))
    x1, y1 = (int(value) + 1 for value in np.max(samples, axis=0))
    bounds = (x0, y0, x1, y1)
    luma = sha256(image[y0:y1, x0:x1].tobytes()).hexdigest()
    return bounds, luma


def _stationary_ball_view(load, side, packet):
    fields = {"recording_id", "index", "frame_sha256", "center_hint_xy_px", "radius_hint_px"}
    if not isinstance(packet, dict) or set(packet) != fields:
        raise ValueError(
            "Choose one original stationary-ball frame and its search region per camera"
        )
    stream, manifest = load(packet["recording_id"])
    if (
        manifest.get("state") != "complete"
        or manifest.get("source") not in {
            "native_camera_diagnostic", "synthetic_camera_setup_fixture",
        }
        or manifest.get("capture_purpose") is not None
    ):
        raise ValueError("Select an independent finalized stationary-ball recording for each side")
    _recording_candidate(side.optics_json, manifest)
    index = packet["index"]
    entry = next((row for row in manifest["frames"] if row["index"] == index), None)
    if (
        not isinstance(index, int) or isinstance(index, bool)
        or entry is None or entry["sha256"] != packet["frame_sha256"]
    ):
        raise ValueError("The stationary-ball frame must match its original payload hash")
    xy = packet["center_hint_xy_px"]
    if not isinstance(xy, list) or len(xy) != 2:
        raise ValueError("Choose an independent ball search center in original image pixels")
    image = decode_recorded_luma(read_payload(stream, entry), manifest["mode"])
    rim = live_optical_rim(image, {"x": xy[0], "y": xy[1]}, packet["radius_hint_px"])
    bounds, region_luma = _ball_region_receipt(image, rim.samples_xy_px)
    return StationaryBallView(side.camera, entry["sha256"], rim.samples_xy_px), {
        "recording_id": manifest["id"], "index": index,
        "original_frame_sha256": entry["sha256"], "original_rim_samples": len(rim.samples_xy_px),
        "original_luma_sha256": sha256(image.tobytes()).hexdigest(),
        "original_ball_region_xyxy_px": bounds,
        "original_ball_region_luma_sha256": region_luma,
    }


def _static_ball_check(load, sources, review, packet):
    fields = {"primary", "secondary", "same_unmoved_ball_confirmed", "measured_ball_radius_mm",
              "min_parallax_deg", "max_ray_separation_mm", "max_same_center_delta_mm"}
    if not isinstance(packet, dict) or set(packet) != fields:
        raise ValueError("Provide both stationary-ball originals and explicit review limits")
    if packet["same_unmoved_ball_confirmed"] is not True:
        raise ValueError("Confirm that the same ball stayed still and neither camera moved")
    (a, a_source), (b, b_source) = (
        _stationary_ball_view(load, side, packet[key])
        for side, key in zip(sources, ("primary", "secondary"), strict=True)
    )
    if a_source["original_luma_sha256"] == b_source["original_luma_sha256"]:
        raise ValueError("Both cameras supplied identical stationary-ball luminance")
    ball_fields = ("original_ball_region_xyxy_px", "original_ball_region_luma_sha256")
    if all(a_source[key] == b_source[key] for key in ball_fields):
        raise ValueError(
            "Both cameras supplied identical stationary-ball luminance in the fitted ball region"
        )
    limits = StaticBallDepthLimits(
        packet["min_parallax_deg"], packet["max_ray_separation_mm"],
        packet["max_same_center_delta_mm"], .003,
    )
    result = review_static_ball_depth(
        review, a, b, same_unmoved_ball_confirmed=True,
        radius_mm=packet["measured_ball_radius_mm"], limits=limits,
    )
    return asdict(result) | {
        "primary_source": a_source, "secondary_source": b_source,
        "evidence_class": "operator_bound_stationary_ball_depth_crosscheck",
    }
