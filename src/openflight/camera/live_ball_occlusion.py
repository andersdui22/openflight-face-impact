"""Look for a larger moving object behind a putative outgoing ball."""

from math import ceil, pi

import cv2 as cv
import numpy as np

from .real_shot_marker_profile import GEOMETRIC_REACQUISITION, adjacent_delivery_numbers


def _measured_slots(row):
    flags = row.get("marker_evidence")
    if flags is None:
        flags = ["observed" if flag else "estimated" for flag in row["observed"]]
    return {i: point for i, (point, flag) in enumerate(zip(row["positions_px"], flags))
            if point is not None and flag == "observed"}


def _measured_motion(left, right, radius, count):
    shared = sorted(left.keys() & right.keys())
    if len(shared) < count:
        return None
    start = np.asarray([left[i] for i in shared])
    end = np.asarray([right[i] for i in shared])
    movement = end.mean(axis=0) - start.mean(axis=0)
    speed = float(np.linalg.norm(movement))
    if (speed < max(2.0, 0.4 * radius)
            or not np.all((end - start) @ (movement / speed) >= 0.3 * speed)):
        return None
    return start, end, movement / speed


def _delivery_run_check(observations):
    receipts = {index: getattr(frame, "driver_sample", None) or {}
                for index, frame, _ in observations}
    numbered = any(
        item.get("delivery_sequence") is not None
        or item.get("provenance") == "media_foundation_stream_sample"
        for item in receipts.values()
    )

    def same_run(left, right):
        if not numbered:
            return True
        for index in range(left, right):
            first, second = receipts.get(index, {}), receipts.get(index + 1, {})
            if second.get("discontinuity") is True or not adjacent_delivery_numbers(
                first.get("delivery_sequence"), second.get("delivery_sequence"),
            ):
                return False
        return True

    return same_run


def _club_approached_address(rows, bracket, address, radius, same_run):
    address = np.asarray(address)
    before, after = bracket
    nearby = [(idx, slots) for idx, slots in sorted(rows.items()) if before - 3 <= idx <= after]
    for (left_index, left), (right_index, right) in zip(nearby, nearby[1:]):
        if right_index != left_index + 1 or not same_run(left_index, after):
            continue
        motion = _measured_motion(left, right, radius, 3)
        if motion is not None:
            start, end, _ = motion
            start_distance = float(np.min(np.linalg.norm(start - address, axis=1)))
            end_distance = float(np.min(np.linalg.norm(end - address, axis=1)))
            if end_distance <= 3.0 * radius and end_distance <= start_distance - 0.25 * radius:
                return True
    return False


def _ball_separates_from_passing_club(rows, bracket, confirmed, balls, address, radius):
    # A club can already be crossing the address in the last stationary
    # ball frame. Two common measured slots at contact are useful only
    # with a coherent neighboring club match and ball/club separation.
    before, after = bracket
    if after != before + 1 or confirmed != after + 1:
        return False
    first = _measured_motion(rows.get(before, {}), rows.get(after, {}), radius, 2)
    second = _measured_motion(rows.get(after, {}), rows.get(confirmed, {}), radius, 3)
    if first is None or second is None:
        return False
    start, _, direction = first
    later_start, later_end, later_direction = second
    if (np.min(np.linalg.norm(start - address, axis=1)) > 2.5 * radius
            or float(direction @ later_direction) < 0.8):
        return False
    initial = np.asarray([balls[after]["x"], balls[after]["y"]])
    final = np.asarray([balls[confirmed]["x"], balls[confirmed]["y"]])
    initial_separation = float(np.linalg.norm(initial - later_start.mean(axis=0)))
    final_separation = float(np.linalg.norm(final - later_end.mean(axis=0)))
    return (np.linalg.norm(initial - address) >= 1.5 * radius
            and final_separation >= initial_separation + 0.5 * radius)


def _connected_foreground(reference, outgoing, bounds, ball_masks, min_area):
    x0, y0, x1, y1 = bounds
    change = cv.absdiff(reference[y0:y1, x0:x1], outgoing[y0:y1, x0:x1])  # pylint: disable=no-member
    mask = (change >= 20).astype(np.uint8)
    for x, y, radius in ball_masks:
        cv.circle(mask, (round(x) - x0, round(y) - y0), ceil(1.25 * radius), 0, -1)  # pylint: disable=no-member
    _, _, stats, _ = cv.connectedComponentsWithStats(mask, connectivity=8)  # pylint: disable=no-member
    return any(area >= min_area for area in stats[1:, 4])


def unsupported_ball_occlusion(observations, report, shot, bracket):
    """Withhold when both outgoing observations are embedded in a broad scene change."""
    if shot is None:
        return False
    before, after = bracket
    confirmed = shot["departure_confirmed_index"]
    if confirmed <= after:
        return False
    x, y = shot["ball_lock_px"]
    radius = shot["ball_lock_radius_px"]
    if radius <= 0:
        return False
    indices = (before, after, confirmed)
    images = {index: frame.image for index, frame, duplicate in observations
              if index in indices and not duplicate}
    balls = {row["index"]: row["ball"] for row in report["frames"]
             if row["index"] in indices and not row["duplicate"] and row["ball"] is not None}
    if not all(index in images and index in balls for index in indices):
        return False
    reference = images[before]
    height, width = reference.shape
    extent = ceil(4.0 * radius)
    bounds = (max(0, round(x) - extent), max(0, round(y) - extent),
              min(width, round(x) + extent + 1), min(height, round(y) + extent + 1))
    # Work in ball-image areas; exposure and the configured ball/marker
    # thresholds remain untouched. Exclude silhouettes of the two balls.
    min_area = 2.5 * pi * radius ** 2
    for index in (after, confirmed):
        ball = balls[index]
        masks = ((x, y, radius), (ball["x"], ball["y"], ball["radius"]))
        if not _connected_foreground(reference, images[index], bounds, masks, min_area):
            return False
    measured = {
        row["index"]: _measured_slots(row) for row in shot["local_clubhead"]["frames"]
        if row.get("candidate_policy") != GEOMETRIC_REACQUISITION
    }
    same_run = _delivery_run_check(observations)
    return not (
        _club_approached_address(measured, bracket, (x, y), radius, same_run)
        or (
            same_run(before, confirmed)
            and _ball_separates_from_passing_club(
                measured, bracket, confirmed, balls, (x, y), radius,
            )
        )
    )
