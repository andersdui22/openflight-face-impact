"""Reopen an automatic native clip for a conditional partial-rim review."""

from dataclasses import asdict
from functools import partial
from hashlib import sha256
from types import SimpleNamespace

import cv2 as cv
import numpy as np

from .contact_pose_path_review import review_native_contact_pose_path
from .continuous_recording import read_payload
from .live_native_rim_size_review import review_native_rim_size
from .live_subpixel_ball_review import _refine_ball_endpoint, review_native_subpixel_ball
from .live_subpixel_pose_review import _refine_pose, review_native_subpixel_pose
from .native_partial_contact_rim import (
    review_native_partial_contact_rim,
    suggest_native_partial_contact_foreground,
)
from .native_perspective_marker_review import review_unlabelled_middle_markers
from .native_replay_detector import saved_detector_settings
from .real_shot_live_metric import _prepare_live_contact, solve_live_contact_bracket
from .real_shot_live_metric_profile import check_replay_calibration, prepare_live_metric_profile
from .real_shot_marker_profile import _fit_profile, marker_profile
from .real_shot_tracking import RealShotTracker
from .recording_observations import decode_recorded_luma

_MAX_REVIEW_BYTES = 64 * 1024**2
_MAX_REVIEW_FRAMES = 160


def _integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _target(manifest, data):
    if (manifest.get("source") != "native_camera_diagnostic"
            or manifest.get("identity", {}).get("backend") != "media_foundation"
            or manifest.get("capture_purpose") != "automatic_shot_window"
            or manifest.get("state") != "complete"
            or manifest["mode"].get("pixel_format") != "NV12"):
        raise ValueError("Choose a complete native automatic clip recorded by this installation")
    frames = manifest["frames"]
    if (not 6 <= len(frames) <= _MAX_REVIEW_FRAMES
            or sum(entry["size"] for entry in frames) > _MAX_REVIEW_BYTES):
        raise ValueError("Choose a shorter retained automatic clip for optical review")
    event = manifest["automatic_shot"]
    bracket = event.get("replay_departure_bracket_indexes")
    index = data.get("target_frame_index")
    if (not _integer(index) or not isinstance(bracket, list)
            or bracket != [index, index + 1] or not 3 <= index < len(frames) - 2
            or event.get("replay_confirmation_frame_index") != index + 2):
        raise ValueError("Choose the stored last stationary frame from this automatic shot")
    frame = frames[index]
    if frame["index"] != index or data.get("target_payload_sha256") != frame["sha256"]:
        raise ValueError("The reviewed foreground does not match the saved target frame hash")
    return index


def _observed_mask(data, dimensions):
    if data.get("confirmed_visible_occluder") is not True:
        raise ValueError("Confirm independently visible foreground in this original frame")
    coords = data.get("observed_occlusion_xyxy")
    if not isinstance(coords, list) or len(coords) != 4 or not all(map(_integer, coords)):
        raise ValueError("Choose an integer foreground rectangle in the original raster")
    x0, y0, x1, y1 = coords
    width, height = dimensions
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ValueError("Keep the foreground rectangle inside the original raster")
    mask = np.zeros((height, width), dtype=np.bool_)
    mask[y0:y1, x0:x1] = True
    return mask


def _tracker(event, club, dimensions):
    return RealShotTracker(
        **saved_detector_settings(event), club_profile=marker_profile(club, dimensions),
    )


def _read_originals(stream, manifest, tracker):
    observations, seen = [], set()
    for i, entry in enumerate(manifest["frames"]):
        if entry["index"] != i:
            raise ValueError("The saved native clip has a frame index gap")
        raw = read_payload(stream, entry)
        receipt = entry.get("driver_sample")
        if (
            not isinstance(receipt, dict)
            or receipt.get("python_received_sha256") != entry["sha256"]
        ):
            raise ValueError("The original frame is missing its native payload receipt")
        image = decode_recorded_luma(raw, manifest["mode"])
        digest = sha256(image.tobytes()).hexdigest()
        duplicate = digest in seen or entry.get("same_recent_luminance") is True
        seen.add(digest)
        tracker.observe_image(
            image, i, duplicate=duplicate, delivery_sequence=receipt.get("delivery_sequence"),
            delivery_discontinuity=receipt.get("discontinuity"),
        )
        observations.append((i, SimpleNamespace(image=image, driver_sample=receipt), duplicate))
    return observations


def _subpixel_variant(review, field, source, *, report_clipped=False):
    try:
        result = asdict(review(*source))
    except (ValueError, cv.error, np.linalg.LinAlgError) as error:  # pylint: disable=no-member
        reason = (
            str(error) if isinstance(error, ValueError)
            else "Subpixel geometry could not be resolved"
        )
        return {
            "baseline": None, "alternative": None, "withheld_reason": reason,
            **({"clipped_lobes_supported": 0} if report_clipped else {}),
        }
    comparison = {
        "baseline": result["baseline_impact"],
        "alternative": result[field],
        "withheld_reason": result["withheld_reason"],
    }
    if "sampling_density" in result:
        comparison["sampling_density"] = {
            "frames": result["sampling_density"],
            "withheld_reason": result["sampling_density_withheld_reason"],
            "physically_validated": False,
        }
    if report_clipped:
        comparison["clipped_lobes_supported"] = sum(
            row["clipped_lobes_supported"] for row in result["pose_fits"]
        )
    return comparison


def _joint_subpixel_impact(source, variants):
    pose, ball = (variants[key] for key in ("marker_pose", "ball_rim"))
    value = {"baseline": pose["baseline"], "alternative": None, "withheld_reason": None}
    if pose["alternative"] is None or ball["alternative"] is None:
        value["withheld_reason"] = "Both independent subpixel alternatives must first qualify"
        return value
    if pose["baseline"] != ball["baseline"]:
        return {**value, "withheld_reason": "Subpixel alternatives must share the same baseline"}

    profile, observations, report, shot = source
    tracks = {row["index"]: row["ball"] for row in report["frames"] if not row["duplicate"]}
    try:
        prepared = _prepare_live_contact(
            profile, observations, report, shot, native_media_foundation=True,
        )
        combined = []
        for index, image, markers, old, rim in zip(
            prepared.bracket, prepared.images, prepared.marker_views,
            prepared.geometries, prepared.rim_samples, strict=True,
        ):
            refined_pose, _, _ = _refine_pose(profile, image, markers)
            center, _, _ = _refine_ball_endpoint(
                profile, image, tracks[index], prepared.search_radius_px, (rim, old[1]),
            )
            combined.append((refined_pose.camera_from_face, center))
        alternative = solve_live_contact_bracket(profile, combined[0], combined[1])
    except (cv.error, np.linalg.LinAlgError):  # pylint: disable=no-member
        return {**value, "withheld_reason": "Joint subpixel geometry could not be resolved"}
    except ValueError as error:
        return {**value, "withheld_reason": str(error)}
    if alternative is None:
        return {**value, "withheld_reason": "Joint subpixel impact exceeded the original limits"}
    return {**value, "alternative": asdict(alternative)}


def _subpixel_variants(profile, rows, report, shot, *, clipped_wings=False):
    source = profile, rows, report, shot
    comparison = {
        "marker_pose": _subpixel_variant(
            review_native_subpixel_pose, "refined_impact", source,
        ),
        "ball_rim": _subpixel_variant(
            review_native_subpixel_ball, "interpolated_impact", source,
        ),
    }
    comparison["joint_pose_and_rim"] = _joint_subpixel_impact(source, comparison)
    if clipped_wings:
        comparison["clipped_marker_pose"] = _subpixel_variant(
            partial(review_native_subpixel_pose, allow_clipped_wings=True),
            "refined_impact", source, report_clipped=True,
        )
    return comparison


def _original_partial_markers(profile, reference, rows, report, index):
    # Refit each original without an angle hint or a previous assignment.
    # Neither a weakened detection nor the previous frame may supply a dot.
    sets = [
        frame["marker_strong_candidates_px"] or ()
        for frame in report["frames"][index - 1:index + 2]
    ]
    first, middle, last = (
        _fit_profile(reference, candidates, None, candidates)[0] for candidates in sets
    )
    if middle and sum(middle["observed"]) >= 4:
        raise ValueError("This original already has four or more independently bound strong dots")
    if any(fit is None or sum(fit["observed"]) < 4 for fit in (first, last)):
        raise ValueError("Both neighboring originals need at least four independently bound strong dots")
    endpoints = ({**first, "index": index - 1}, {**last, "index": index + 1})
    return review_unlabelled_middle_markers(
        profile, rows[index - 1:index + 2], endpoints, sets[1],
    )


def review_recorded_native_partial_rim(stream, manifest, data):
    """Review original pixels against the old saved calibration, without saving."""
    if data.get("id") != manifest["id"]:
        raise ValueError("Choose the open original recording")
    operation = data.get("operation", "review")
    if operation not in (
        "review", "suggest_foreground", "compare_pose_paths", "compare_subpixel",
        "review_partial_markers", "stress_ball_rim",
    ):
        raise ValueError("Choose a supported native Replay review")
    allow_earlier = data.get("allow_earlier_address", False)
    if not isinstance(allow_earlier, bool) or (
        allow_earlier and operation not in ("review", "suggest_foreground")
    ):
        raise ValueError("Earlier address originals are only supported for optical edge review")
    clipped_wings = data.get("review_clipped_marker_wings", False)
    if not isinstance(clipped_wings, bool) or (clipped_wings and operation != "compare_subpixel"):
        raise ValueError("Clipped marker wings are only supported for the subpixel comparison")
    pose_neighbor = data.get("pose_neighbor", "prior")
    if pose_neighbor not in ("prior", "following") or (
        "pose_neighbor" in data and operation != "compare_pose_paths"
    ):
        raise ValueError("Choose an earlier or later original only for the pose comparison")
    index = _target(manifest, data)
    club = data.get("club_profile")
    check_replay_calibration(manifest, data.get("club_id"), club)
    prepared = prepare_live_metric_profile(manifest, club, club["live_metric_setup"])
    mask = _observed_mask(data, prepared.calibration.image_size) if operation == "review" else None
    event = manifest["automatic_shot"]
    tracker = _tracker(event, club, prepared.calibration.image_size)
    rows = _read_originals(stream, manifest, tracker)
    report = tracker.report()
    shots = report["shots"]
    if (len(shots) != 1 or shots[0]["departure_bracket_indexes"] != [index, index + 1]
            or shots[0]["departure_confirmed_index"] != index + 2):
        raise ValueError("Replay does not corroborate the stored departure bracket")
    scope = {
        "recording_id": manifest["id"],
        "target_frame_index": index,
        "target_payload_sha256": manifest["frames"][index]["sha256"],
        "profile_revision": prepared.revision,
        "archived": False,
    }
    if operation == "review_partial_markers":
        compared = _original_partial_markers(prepared, club["reference_px"], rows, report, index)
        return {**asdict(compared), **scope, "status": "conditional_partial_marker_review"}
    if operation == "compare_subpixel":
        return {
            **scope, "status": "conditional_subpixel_comparison",
            "frame_indexes": [index, index + 1],
            "comparison": _subpixel_variants(
                prepared, rows, report, shots[0], clipped_wings=clipped_wings,
            ),
            "physically_validated": False, "sensor_contact_time_known": False,
        }
    if operation == "stress_ball_rim":
        stress = review_native_rim_size(prepared, rows, report, shots[0])
        return {
            **scope, "status": "conditional_ball_rim_stress",
            "frame_indexes": stress.frame_indexes,
            "delivery_sequences": stress.delivery_sequences,
            "original_luma_sha256": stress.original_luma_sha256,
            "size_shifts": {
                "attempted": stress.attempted, "supported": stress.supported,
                "largest_supported_shift_mm": stress.largest_supported_shift_mm,
            },
            "sector_omissions": asdict(stress.sector_omissions),
            "physically_validated": False, "sensor_contact_time_known": False,
        }
    if operation == "compare_pose_paths":
        comparison = review_native_contact_pose_path(
            prepared, rows, report, shots[0], neighbor=pose_neighbor,
        )
        return {
            **asdict(comparison), **scope, "status": "conditional_pose_path_comparison",
            "physically_validated": False, "sensor_contact_time_known": False,
        }
    options = {
        "target_frame_index": index,
        "target_luma_sha256": sha256(rows[index][1].image.tobytes()).hexdigest(),
        "max_address_center_spread_mm": 4., "depth_margin_mm": 2., "outline_margin_mm": .5,
        "allow_earlier_address": allow_earlier,
    }
    if operation == "suggest_foreground":
        suggestion = suggest_native_partial_contact_foreground(
            prepared, rows, report, shots[0], **options,
        )
        return {
            **scope, "status": "foreground_suggestion_only", "physically_validated": False,
            "suggestion": asdict(suggestion) if suggestion is not None else None,
        }
    result = review_native_partial_contact_rim(
        prepared, rows, report, shots[0], independently_observed_mask=mask, **options,
    )
    return {**asdict(result), **scope, "status": "conditional_visible_rim_review"}
