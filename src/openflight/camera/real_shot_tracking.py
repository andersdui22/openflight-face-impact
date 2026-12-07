"""Image-plane shot segmentation for one offline recording.

The result is a diagnostic estimate. It is not a calibrated contact time,
not a millimetre measurement unless the caller supplies an explicit face
model, and not evidence that a physical shot was measured.
"""

from copy import copy
from functools import cache, partial
from statistics import median

import cv2 as cv
import numpy as np

from .experimental_face_markers import (
    extract_offline_marker_components,
    extract_unlabelled_bright_markers,
)
from .offline_marker_tracking import MarkerTracker, TrackingConfig
from .real_shot_marker_profile import (
    GEOMETRIC_REACQUISITION,
    adjacent_delivery_numbers,
    contact_marker_window,
    match_profile_window,
)

# OpenCV's native members are not visible to pylint.
# pylint: disable=no-member
VERSION = "real-shot-tracking-i1-club-profiles"
_IR_BALL_LEVELS = (105, 85)
_IR_BALL_MIN_AREA = 95
_CLUBHEAD_CONFIG = TrackingConfig(
    residual_px=2.0, ambiguity_margin_px=0.75, step_px=40.0, max_missing=8
)


def _complex_mean(points):
    if points is None or len(points) == 0:
        return None
    array = np.asarray(points, dtype=float)
    if not np.isfinite(array).all():
        return None
    return array.mean(axis=0)


def marker_points(image, ball, *, mask_radius_margin, marker_threshold=200):
    """Return bright marker centres, optionally after the legacy ball mask."""
    raster = image
    if ball is not None and mask_radius_margin is not None:
        raster = image.copy()
        radius = round(ball["radius"]) + mask_radius_margin
        cv.circle(raster, (round(ball["x"]), round(ball["y"])), radius, 0, -1)
    try:
        found = extract_unlabelled_bright_markers(
            raster,
            threshold=marker_threshold,
            min_area_px=4,
            max_area_px=80,
            expected_count=None,
        )
    except ValueError:
        return None
    points = found.centres_px
    if ball is not None and mask_radius_margin is None and len(points):
        delta = points - np.array([ball["x"], ball["y"]])
        points = points[np.linalg.norm(delta, axis=1) > ball["radius"]]
    return [point.tolist() for point in points]


class RealShotTracker:
    """Segment repeated image-plane departures and keep the clubhead pose."""

    def __init__(
        self, face_corners_mm=None, ball_threshold=140, ball_minimum_area=80, marker_threshold=200,
        club_profile=None
    ):
        self.clubhead = MarkerTracker(config=_CLUBHEAD_CONFIG)
        self.face_corners_mm = _face_corners(face_corners_mm)
        self.club_profile = club_profile
        self.ball_threshold = ball_threshold
        self.ball_minimum_area = ball_minimum_area
        self.marker_threshold = marker_threshold
        self.phase = "seeking"
        self.samples = []
        self.lock = None
        self.pending = None
        self.last_stable = None
        self.missing = 0
        self.frames = []
        self._delivery_sequences = {}
        self._delivery_discontinuities = set()
        self.shots = []
        self._open = None
        self.address_size_unstable = False
        self._previous_distinct_index = None

    def observe_image(  # pylint: disable=too-many-arguments
        self, image, index, *, duplicate=False, localized_ball=None,
        detect_clubhead=True, delivery_sequence=None, delivery_discontinuity=False,
    ):
        """Update pose; native sequence corroborates adjacency, never exposure time."""
        if delivery_sequence is not None:
            self._delivery_sequences[index] = delivery_sequence
        if delivery_discontinuity is True:
            self._delivery_discontinuities.add(index)
        if duplicate:
            ball, ball_source, exclusion, points, strong = None, "duplicate", None, None, None
        else:
            ball, ball_source = (localized_ball if localized_ball is not None
                                 else _shot_ball(image, self.ball_threshold, self.ball_minimum_area))
            exclusion, points, strong = None, None, None
            if detect_clubhead:
                exclusion = ball if ball is not None else self._flight_exclusion(index)
                points, strong = _marker_observations(
                    image, exclusion, self.marker_threshold, use_profile=self.club_profile is not None
                )
        tracking = self.clubhead.update(
            points if self.club_profile is None else None, duplicate=duplicate
        )
        positions = [
            track["position_px"] for track in tracking["tracks"] if track["position_px"] is not None
        ]
        center = _complex_mean(positions) if len(positions) == 4 and all(
            track["observed"] for track in tracking["tracks"]
        ) else None
        self.frames.append(
            {
                "index": index,
                "ball": ball,
                "duplicate": duplicate,
                "ball_source": ball_source,
                "marker_ball_exclusion": "observed"
                if ball
                else "projected_mask"
                if exclusion
                else None,
                "marker_candidates_px": points,
                "marker_strong_candidates_px": strong,
                "marker_positions_observed": [track["observed"] for track in tracking["tracks"]],
                "clubhead_status": tracking["status"],
                "clubhead_generation": track_generation(tracking),
                "clubhead_center_px": None
                if center is None
                else [float(center[0]), float(center[1])],
                "marker_positions_px": [track["position_px"] for track in tracking["tracks"]],
            }
        )
        if len(self.frames) > 1 and self.frames[-2]["index"] != index - 1:
            self.pending = None
            if self.phase == "seeking":
                self.samples.clear()
        if not duplicate:
            self._observe_ball(ball, index)
            self._previous_distinct_index = index

    def _flight_exclusion(self, index):
        # Exclude a likely ball fragment for one missing post-departure frame.
        # This mask is never supplied to the ball observer or emitted as a detection.
        if self.phase != "cooldown" or len(self.frames) < 2:
            return None
        first, second = self.frames[-2], self.frames[-1]
        a, b = first["ball"], second["ball"]
        if a is None or b is None or (first["index"], second["index"]) != (index - 2, index - 1):
            return None
        radius = max(a["radius"], b["radius"])
        if not radius <= _distance(a, b) <= 8 * radius:
            return None
        return {"x": 2 * b["x"] - a["x"], "y": 2 * b["y"] - a["y"], "radius": radius + 6}

    def _observe_ball(self, ball, index):
        if self.phase == "cooldown":
            self._cooldown(ball)
            return
        if ball is None:
            self.missing += 1
            self.address_size_unstable = False
            if self.phase == "seeking":
                self.samples.clear()
            elif self.missing > 5:
                self._reset_lock()
            return
        returned_after_gap = self.missing > 0
        self.missing = 0
        if self.lock is None:
            self._accumulate(ball, index)
            return
        if returned_after_gap and _distance(ball, self.lock) <= self._stationary_limit():
            # A new observation at address after occlusion could be a
            # replacement ball or another circular image, not continuity.
            self._renew_address(ball, index)
            return
        self._follow_locked_ball(ball, index)

    def _stationary_limit(self):
        return _stationary_tolerance(self.lock["radius"])

    def _renew_address(self, ball, index):
        self._reset_lock()
        self.phase = "seeking"
        self._accumulate(ball, index)

    def _follow_locked_ball(self, ball, index):
        distance = _distance(ball, self.lock)
        limit = self._stationary_limit()
        if distance <= limit:
            if self._open is not None:
                x, y = self._open["ball_lock_px"]
                original_radius = self._open["ball_lock_radius_px"]
                moved = np.hypot(ball["x"] - x, ball["y"] - y) > limit
                size_changed = abs(ball["radius"] - original_radius) > _stationary_tolerance(
                    original_radius,
                )
                if moved or size_changed:
                    # The rolling median absorbs noise but must not follow a
                    # reflection that drifts or changes size at the address.
                    self._renew_address(ball, index)
                    self.address_size_unstable = size_changed and not moved
                    return
            self.pending = None
            self.last_stable = {
                "index": index,
                "distance": distance,
                "positions": self._positions(),
            }
            self.samples.append(ball)
            self.lock = _median_lock(self.samples[-5:])
            return
        threshold = max(2.0, self.lock["radius"] * 0.5)
        if distance < threshold:
            return
        if self.pending is None or self._previous_distinct_index != self.pending["index"]:
            self.pending = {"index": index, "distance": distance, "ball": ball}
            return
        outward = distance - self.pending["distance"] >= max(2.0, self.lock["radius"] * 0.2)
        if outward and _aligned(self.lock, self.pending["ball"], ball):
            self._confirm(index)
            return
        self.pending = {"index": index, "distance": distance, "ball": ball}

    def _accumulate(self, ball, index):
        self.samples.append(ball)
        if len(self.samples) < 3:
            return
        lock = _median_lock(self.samples[-3:])
        limit = _stationary_tolerance(lock["radius"])
        steady_center = all(_distance(sample, lock) <= limit for sample in self.samples[-3:])
        steady_radius = all(
            abs(sample["radius"] - lock["radius"]) <= limit for sample in self.samples[-3:]
        )
        self.address_size_unstable = steady_center and not steady_radius
        if steady_center and steady_radius:
            self.lock = lock
            self.phase = "locked"
            self.last_stable = {"index": index, "distance": 0.0, "positions": self._positions()}
            self._open = {
                "lock_frame_index": index,
                "ball_lock_px": [lock["x"], lock["y"]],
                "ball_lock_radius_px": lock["radius"],
            }

    def _confirm(self, index):
        previous = self.last_stable
        first_motion_index = self.pending["index"]
        bracket = [previous["index"], first_motion_index]
        contact = None
        positions = None
        if first_motion_index == previous["index"] + 1:
            threshold = max(2.0, self.lock["radius"] * 0.5)
            fraction = (threshold - previous["distance"]) / (
                self.pending["distance"] - previous["distance"]
            )
            contact = previous["index"] + fraction
            positions = previous["positions"]
        point = _face_point([self.lock["x"], self.lock["y"]], positions, self.face_corners_mm)
        self.shots.append(
            {
                "shot_number": len(self.shots) + 1,
                "evidence_class": "unverified_image_sequence",
                "physically_validated": False,
                "calibration_id": None,
                "sensor_exposure_timestamp": None,
                "timing_basis": "image_plane_departure_interpolation"
                if contact is not None
                else "image_plane_departure_bracket",
                "departure_bracket_indexes": bracket,
                "lock_frame_index": None if self._open is None else self._open["lock_frame_index"],
                "coordinate_frame_index": previous["index"] if positions is not None else None,
                "contact_frame_estimate": contact,
                "departure_confirmed_index": index,
                "ball_lock_px": [self.lock["x"], self.lock["y"]],
                "ball_lock_radius_px": self.lock["radius"],
                "clubhead_generation": self.frames[-1]["clubhead_generation"]
                if self.frames
                else None,
                "marker_positions_px": positions,
                **point,
            }
        )
        self.phase = "cooldown"
        self.missing = 0
        self._reset_lock()

    def _cooldown(self, ball):
        if ball is None:
            self.missing += 1
            if self.missing >= 6:
                self.phase = "seeking"
                self.missing = 0
            return
        self.missing = 0

    def _reset_lock(self):
        self.samples = []
        self.lock = None
        self.pending = None
        self.last_stable = None
        self._open = None
        self.address_size_unstable = False

    def _positions(self):
        if not self.frames:
            return None
        frame = self.frames[-1]
        positions = frame["marker_positions_px"]
        if (
            frame["clubhead_status"] not in {"observed", "reacquired"}
            or len(positions) != 4
            or not all(frame["marker_positions_observed"])
        ):
            return None
        return positions

    def report(self):
        """Return the unverified image-plane shots accumulated so far."""
        return {
            "version": VERSION,
            "evidence_class": "unverified_image_sequence",
            "physically_validated": False,
            "sensor_exposure_known": False,
            "benchmark_v11_unchanged": True,
            "shots": [
                _with_contact_pose(
                    self.frames, shot, self.club_profile, self._delivery_sequences,
                    self._delivery_discontinuities,
                )
                for shot in self.shots
            ],
            "frames": self.frames,
        }


def _face_corners(value):
    if value is None:
        return None
    corners = np.asarray(value, dtype=float)
    if corners.shape != (4, 2) or not np.isfinite(corners).all():
        raise ValueError("face corners must be four finite points")
    return corners


def track_generation(tracking):
    """Return the local generation encoded in an unlabelled track id."""
    for track in tracking["tracks"]:
        identity = track["id"]
        if identity.startswith("T") and "." in identity:
            return int(identity[1:].split(".", 1)[0])
    return None


def _stationary_tolerance(radius):
    return max(2.0, radius * 0.35)


def _distance(ball, lock):
    return float(np.hypot(ball["x"] - lock["x"], ball["y"] - lock["y"]))


def _aligned(lock, previous, current):
    first = np.array([previous["x"] - lock["x"], previous["y"] - lock["y"]])
    second = np.array([current["x"] - lock["x"], current["y"] - lock["y"]])
    denom = float(np.linalg.norm(first) * np.linalg.norm(second))
    if denom == 0:
        return False
    return float(np.dot(first, second)) >= 0.7 * denom


def _median_lock(samples):
    return {
        "x": float(median(sample["x"] for sample in samples)),
        "y": float(median(sample["y"] for sample in samples)),
        "radius": float(median(sample["radius"] for sample in samples)),
    }


def _face_point(ball_xy, positions, corners):
    result = {
        "face_u": None,
        "face_v": None,
        "x_mm": None,
        "y_mm": None,
        "coordinate_status": "unavailable",
        "face_model": None,
    }
    source = None if positions is None else np.asarray(positions, dtype=np.float32).reshape(4, 2)
    if source is None or not np.isfinite(source).all():
        return result
    square = np.array([[0, 0], [1, 0], [0, 1], [1, 1]], np.float32)
    try:
        normalized = cv.getPerspectiveTransform(source, square)
        mapped = cv.perspectiveTransform(np.array([[ball_xy]], np.float32), normalized)[0, 0]
        result["face_u"], result["face_v"] = float(mapped[0]), float(mapped[1])
    except cv.error:
        return result
    inside = 0.0 <= result["face_u"] <= 1.0 and 0.0 <= result["face_v"] <= 1.0
    if not inside:
        result["coordinate_status"] = "outside_marker_quadrilateral"
        return result
    result["coordinate_status"] = "image_plane_normalized"
    if corners is None:
        return result
    try:
        homography = cv.getPerspectiveTransform(source, corners.astype(np.float32))
        millimetres = cv.perspectiveTransform(np.array([[ball_xy]], np.float32), homography)[0, 0]
    except cv.error:
        return result
    result.update(
        {
            "x_mm": float(millimetres[0]),
            "y_mm": float(millimetres[1]),
            "coordinate_status": "explicit_face_model_mm",
            "face_model": "explicit_unverified",
        }
    )
    return result


def _shot_ball(image, threshold, minimum_area):
    from .recording_observations import _ball_candidates

    primary_levels = dict.fromkeys((threshold, round(threshold * 0.8)))
    for level in primary_levels:
        candidates = _ball_candidates(image, level, minimum_area)
        if candidates:
            return (candidates[0], "configured") if len(candidates) == 1 else (None, "ambiguous")
    # Restore small gaps in an uneven IR highlight without merging larger structures.
    closed = cv.morphologyEx(image, cv.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    for level in _IR_BALL_LEVELS:
        if level > threshold:
            continue
        candidates = _ball_candidates(closed, level, min(minimum_area, _IR_BALL_MIN_AREA))
        if candidates:
            return (candidates[0], "dim_ir") if len(candidates) == 1 else (None, "ambiguous")
    return None, "not_detected"


def _isolated_marker_components(image, ball, level):
    try:
        shapes = extract_offline_marker_components(
            image, threshold=level, min_area_px=4, max_area_px=80
        )
    except ValueError:
        return None
    points = []
    for shape in shapes:
        x, y, width, height = shape.bounds_px
        if ball is not None:
            dx = max(x - ball["x"], ball["x"] - (x + width - 1), 0)
            dy = max(y - ball["y"], ball["y"] - (y + height - 1), 0)
            if np.hypot(dx, dy) <= ball["radius"] + 2:
                continue
        points.append(list(shape.weighted_centroid_px))
    return points


def _marker_observations(image, ball, threshold, *, use_profile):
    components = partial(_isolated_marker_components, image, ball)
    if not use_profile:
        return _shot_marker_points(image, ball, threshold, components)
    # Both stages request the same image, exclusion and thresholds. Reuse only
    # their extracted components; their candidate acceptance rules stay separate.
    cached_components = cache(components)
    points, strong = _shot_marker_points(image, ball, threshold, cached_components)
    return _profile_candidates(threshold, points, strong, cached_components)


def _shot_marker_points(image, ball, threshold, components):
    primary = marker_points(image, ball, mask_radius_margin=None, marker_threshold=threshold)
    if primary is None or len(primary) >= 4:
        return primary, primary
    strong = primary
    # Pixel support preserves tiny and elongated spots rejected by contour-roundness.
    # Include weaker candidates only while the stronger set is still distinguishable.
    for factor in (1, 0.7, 0.55):
        weaker = components(max(1, round(factor * threshold)))
        if not weaker or not len(primary) < len(weaker) <= 4:
            continue
        if not primary:
            primary = weaker
            if factor == 1:
                strong = primary
            continue
        distances = np.linalg.norm(np.asarray(primary)[:, None] - np.asarray(weaker), axis=2)
        matches = distances <= 1.5
        if np.all(matches.sum(axis=1) == 1) and np.all(matches.sum(axis=0) <= 1):
            extra = [point for index, point in enumerate(weaker) if not matches[:, index].any()]
            primary = primary + extra
            if factor == 1:
                strong = primary
    return primary, strong



def _profile_candidates(level, primary, strong, components):
    # A club reference can reject unrelated reflections but cannot create observations.
    if primary is None:
        return None, None
    combined = list(primary)
    reliable = list(strong or ())
    for factor in (1, 0.7, 0.55):
        candidates = components(max(1, round(factor * level)))
        for point in candidates or ():
            xy = np.asarray(point)
            neighbors = [other for other in combined if np.linalg.norm(xy - other) <= 2]
            if not neighbors:
                combined.append(point)
            if factor == 1 and not neighbors:
                reliable.append(point)
            elif factor == 1 and len(neighbors) == 1 and neighbors[0] not in reliable:
                weaker = neighbors[0]
                # A stricter detection must support its own location. Multiple
                # bright cores near a weak centroid do not validate that centroid.
                if sum(np.linalg.norm(np.asarray(core) - weaker) <= 2 for core in candidates) == 1:
                    combined[combined.index(weaker)] = point
                    reliable.append(point)
            if len(combined) > 8:
                # A crowded weak tier adds no evidence. Keep the intact strong
                # tier for the separate geometry matcher, never a ranked subset.
                return (reliable, reliable) if factor < 1 and 4 <= len(reliable) <= 8 else (None, None)
    return combined, reliable


def _plausible_local_anchor(points):
    if points is None or len(points) != 4:
        return False
    quad = np.asarray(points, np.float32)
    hull = cv.convexHull(quad)
    distances = np.linalg.norm(quad[:, None] - quad, axis=2)[np.triu_indices(4, 1)]
    return (
        len(hull) == 4
        and cv.contourArea(hull) >= 64
        and 5 <= min(distances) <= max(distances) <= 100
    )


def _local_observation(frame, result, anchor_points, candidate_policy):
    status = result["status"]
    positions = [t["position_px"] for t in result["tracks"][:4]]
    observed = [t["observed"] for t in result["tracks"][:4]]
    center, angle = None, None
    if status in {"observed", "reacquired"} and sum(observed) >= 3:
        # A partial fit is a model-based diagnostic in image coordinates, never a face estimate.
        target = np.asarray(positions)
        u = np.asarray(anchor_points) @ np.array([1, 1j])
        v = (target @ np.array([1, 1j]))[observed]
        source = u[observed]
        centered = source - source.mean()
        rotation = np.vdot(centered, v - v.mean()) / np.vdot(centered, centered).real
        fit_center = (u.mean() - source.mean()) * rotation + v.mean()
        if all(observed):
            center = target.mean(axis=0).tolist()
        else:
            center = [float(fit_center.real), float(fit_center.imag)]
        angle = float(np.angle(rotation, deg=True))
        status = "matched_full" if all(observed) else "matched_partial"
    return {
        "index": frame["index"],
        "status": status,
        "positions_px": positions if center is not None else [],
        "observed": observed if center is not None else [],
        "image_plane_center_px": center,
        "angle_relative_to_anchor_deg": angle,
        "candidate_policy": candidate_policy,
        "match_residual_px": result.get("residual_px"),
        "match_margin_px": result.get("margin_px"),
    }



def _local_match(tracker, frame):
    points = frame["marker_candidates_px"]
    if frame.get("duplicate"):
        return tracker, tracker.update(None, duplicate=True), "duplicate"
    strong, ball = frame.get("marker_strong_candidates_px"), frame.get("ball")
    if tracker.last is None or len(points or ()) != 4 or len(strong or ()) != 3 or ball is None:
        return tracker, tracker.update(points), "all_candidates"
    full_tracker = copy(tracker)
    full = full_tracker.update(points)
    if full["status"] in {"observed", "reacquired"}:
        return full_tracker, full, "all_candidates"
    # If exactly one weaker extra spoiled the match, require independent
    # geometry for the three stronger dots and ball overlap at the missing dot.
    partial_tracker = copy(tracker)
    partial = partial_tracker.update(strong)
    if partial["status"] in {"observed", "reacquired"}:
        hidden = next((t["position_px"] for t in partial["tracks"] if not t["observed"]), None)
        if hidden is not None:
            distance = np.hypot(hidden[0] - ball["x"], hidden[1] - ball["y"])
            if distance <= ball["radius"] + 2:
                return partial_tracker, partial, "strong_subset_ball_overlap"
    return full_tracker, full, "all_candidates"


def _local_clubhead(frames, bracket):
    # Reacquire within a short post-shot neighborhood without transferring setup IDs.
    before = bracket[0]
    first, last = contact_marker_window(bracket)
    nearby = [f for f in frames if first <= f["index"] <= last]
    anchors = [f for f in nearby if _plausible_local_anchor(f["marker_candidates_px"])]
    if not anchors:
        return {"anchor_index": None, "frames": []}
    anchor = min(anchors, key=lambda frame: abs(frame["index"] - before))
    index, points = anchor["index"], anchor["marker_candidates_px"]
    result = {}
    for direction in (-1, 1):
        tracker = MarkerTracker(
            config=_CLUBHEAD_CONFIG, reference=(points, {"scope": "shot_local"})
        )
        for frame in nearby if direction == 1 else reversed(nearby):
            if direction * (frame["index"] - index) >= 0:
                tracker, match, policy = _local_match(tracker, frame)
                result[frame["index"]] = _local_observation(frame, match, points, policy)
    return {"anchor_index": index, "frames": [result[key] for key in sorted(result)]}



def _with_contact_pose(frames, shot, club_profile, delivery_sequences, delivery_discontinuities):
    bracket = shot["departure_bracket_indexes"]
    local = (
        _local_clubhead(frames, bracket) if club_profile is None
        else match_profile_window(
            frames, bracket, club_profile, delivery_sequences=delivery_sequences,
            delivery_discontinuities=delivery_discontinuities,
        )
    )
    deliveries = (
        tuple(delivery_sequences.get(index) for index in bracket) if delivery_sequences else None
    )
    contact_pose = _contact_pose(
        shot, local, deliveries=deliveries,
        delivery_discontinuity=bracket[1] in delivery_discontinuities,
    )
    if contact_pose.get("withheld_reason") == "nonconsecutive_native_deliveries":
        shot = {
            **shot, "timing_basis": "image_plane_departure_bracket", "contact_frame_estimate": None,
        }
    return {**shot, "local_clubhead": local, "contact_pose_2d": contact_pose}


def _reliable_observations(frame):
    evidence = frame.get("marker_evidence")
    return frame["observed"] if evidence is None else [value == "observed" for value in evidence]


def _contact_pose(shot, local, *, deliveries=None, delivery_discontinuity=False):
    before, after = shot["departure_bracket_indexes"]
    endpoints = {f["index"]: f for f in local["frames"] if f["index"] in (before, after)}
    result = {
        "bracket_indexes": [before, after],
        "endpoints": [endpoints.get(index) for index in (before, after)],
        "status": "unavailable",
        "estimate": None,
        "sensor_contact_time_known": False,
    }
    if delivery_discontinuity or (
        deliveries is not None and not adjacent_delivery_numbers(*deliveries)
    ):
        return {**result, "withheld_reason": "nonconsecutive_native_deliveries"}
    fraction_frame = shot["contact_frame_estimate"]
    if after != before + 1 or fraction_frame is None or not before < fraction_frame < after:
        return result
    a, b = result["endpoints"]
    if (a is None or b is None or a["image_plane_center_px"] is None
            or b["image_plane_center_px"] is None
            or any(row.get("candidate_policy") == GEOMETRIC_REACQUISITION for row in (a, b))
            or sum(left and right for left, right in zip(
                _reliable_observations(a), _reliable_observations(b)
            )) < 3):
        return result
    fraction = fraction_frame - before
    start = np.asarray(a["image_plane_center_px"])
    displacement = np.asarray(b["image_plane_center_px"]) - start
    center = start + fraction * displacement
    first = a["angle_relative_to_anchor_deg"]
    delta = (b["angle_relative_to_anchor_deg"] - first + 180) % 360 - 180
    return {
        **result,
        "status": "estimated_image_plane",
        "estimate": {
            "method": "linear_image_pose_at_ball_displacement_proxy",
            "fraction_of_frame_index_interval": fraction,
            "center_px": center.tolist(),
            "bracket_displacement_px": displacement.tolist(),
            "bracket_rotation_delta_deg": float(delta),
            "angle_relative_to_anchor_deg": float(first + fraction * delta),
            "physically_validated": False,
        },
    }


def _detect_ball(image, threshold, minimum_area):
    from .recording_observations import ball_observation

    return ball_observation(image, threshold, minimum_area)


def legacy_ball_departures(frames):
    """Count departures the unchanged BallContinuity state machine can confirm."""
    from .recording_observations import BallContinuity

    tracker = BallContinuity()
    confirmed = []
    previous = None
    for index, image in enumerate(frames):
        ball = _detect_ball(image, 140, 80)
        state = tracker.observe(ball, False)
        if state == "ball_departed" and previous != "ball_departed":
            confirmed.append(index)
        previous = state
    return confirmed


def legacy_clubhead_generations(frames):
    """Return per-frame generations for the default benchmark tracker."""
    tracker = MarkerTracker()
    generations = []
    centers = []
    for image in frames:
        ball = _detect_ball(image, 140, 80)
        points = marker_points(image, ball, mask_radius_margin=2)
        tracking = tracker.update(points if points is not None else None)
        generations.append(track_generation(tracking))
        positions = [
            track["position_px"] for track in tracking["tracks"] if track["position_px"] is not None
        ]
        center = _complex_mean(positions) if len(positions) == 4 else None
        centers.append(None if center is None else center)
    return generations, centers


def synthetic_two_shot_sequence():
    """Build a labelled synthetic sequence. It is not a golf recording."""
    homes = np.array([[60, 45], [100, 45], [56, 75], [104, 75]], dtype=float)
    order = np.lexsort((homes[:, 0], homes[:, 1]))
    homes = homes[order]
    corners = np.array([[-22, 12], [22, 12], [-22, -12], [22, -12]], dtype=float)
    frames = []
    quads = []
    for index in range(46):
        raster = np.full((120, 160), 12, np.uint8)
        shift = np.array([0.35 * index, 0.0])
        truth = homes + shift
        quads.append(truth.copy())
        hidden = 10 <= index <= 14
        for number, point in enumerate(truth):
            if hidden and number >= 2:
                continue
            jitter = 0.0 if index < 2 else ((index * 17 + number * 5) % 7 - 3) * 0.15
            centre = (int(round(point[0] + jitter)), int(round(point[1])))
            cv.circle(raster, centre, 2, 255, -1)
        ball = _synthetic_ball(index)
        if ball is not None:
            cv.circle(raster, (int(round(ball[0])), int(round(ball[1]))), 10, 180, -1)
        frames.append(raster)
    return {
        "evidence_class": "synthetic",
        "frames": frames,
        "face_corners_mm": corners,
        "truth": {
            "first_motion_indexes": (10, 37),
            "stable_ranges": ((4, 9), (33, 36)),
            "ball_centers": ((78.0, 62.0), (40.0, 100.0)),
            "motion_step_px": 7.0,
            "radius_px": 10.0,
            "threshold_px": 5.0,
            "occlusion_indexes": tuple(range(10, 15)),
            "marker_quads": quads,
        },
    }


def _synthetic_ball(index):
    # Alternating segmentation offset. The true address position stays fixed.
    offset = (1, -1, 1, -1, 1, -1, 0, 1, -1, 0)
    if index < 10:
        return (78.0 + offset[index], 62.0)
    if index < 21:
        return (78.0 + (index - 9) * 7.0, 62.0)
    if 29 <= index < 37:
        return (40.0 + offset[index - 29], 100.0)
    if 37 <= index < 44:
        return (40.0 + (index - 36) * 7.0, 100.0)
    return None


def _rms(errors):
    if not errors:
        return None
    return float(np.sqrt(np.mean(np.square(errors))))


def measure_synthetic_sequence(sequence=None):
    """Compare the legacy path and this tracker on one synthetic sequence."""
    sequence = synthetic_two_shot_sequence() if sequence is None else sequence
    frames = sequence["frames"]
    truth = sequence["truth"]
    legacy_departures = legacy_ball_departures(frames)
    legacy_generations, _legacy_centers = legacy_clubhead_generations(frames)
    tracker = RealShotTracker(face_corners_mm=sequence["face_corners_mm"])
    for index, image in enumerate(frames):
        tracker.observe_image(image, index)
    report = tracker.report()
    report["evidence_class"] = "synthetic"
    for shot in report["shots"]:
        shot["evidence_class"] = "synthetic"
    contact_truth = [
        start - 1 + truth["threshold_px"] / truth["motion_step_px"]
        for start in truth["first_motion_indexes"]
    ]
    candidate_contacts = [shot["contact_frame_estimate"] for shot in report["shots"]]
    legacy_errors = [abs(index - contact_truth[0]) for index in legacy_departures[:1]]
    candidate_errors = [
        None if estimate is None else abs(estimate - expected)
        for estimate, expected in zip(candidate_contacts, contact_truth)
    ]
    stable = range(*truth["stable_ranges"][0])
    raw_ball, locked_ball = _ball_jitter(frames, report, truth, stable)
    retained = _near_ball_retention()
    metrics = {
        "evidence_class": "synthetic",
        "physically_validated": False,
        "input": "synthetic_two_shot_sequence",
        "legacy_confirmed_departures": len(legacy_departures),
        "candidate_confirmed_departures": len(report["shots"]),
        "legacy_departure_error_frames": None if not legacy_errors else legacy_errors[0],
        "candidate_departure_error_frames": None if not candidate_errors else candidate_errors[0],
        "candidate_second_shot_error_frames": candidate_errors[1]
        if len(candidate_errors) > 1
        else None,
        "legacy_clubhead_generations": sorted(
            {value for value in legacy_generations if value is not None}
        ),
        "candidate_clubhead_generations": sorted(
            {
                frame["clubhead_generation"]
                for frame in report["frames"]
                if frame["clubhead_generation"] is not None
            }
        ),
        "legacy_ball_jitter_px": raw_ball,
        "candidate_ball_lock_error_px": locked_ball,
        "legacy_near_ball_markers": retained["legacy"],
        "candidate_near_ball_markers": retained["candidate"],
        "shot_coordinate_status": [shot["coordinate_status"] for shot in report["shots"]],
        "first_shot_mm": None
        if not report["shots"]
        else [report["shots"][0]["x_mm"], report["shots"][0]["y_mm"]],
        "first_shot_mm_error": _millimetre_error(sequence, report),
        "legacy_face_mm": None,
    }
    return report, metrics


def _millimetre_error(sequence, report):
    shot = report["shots"][0] if report["shots"] else None
    if shot is None or shot["x_mm"] is None:
        return None
    quad = sequence["truth"]["marker_quads"][shot["coordinate_frame_index"]]
    homography = cv.getPerspectiveTransform(
        np.asarray(quad, np.float32),
        sequence["face_corners_mm"].astype(np.float32),
    )
    ball = np.asarray(sequence["truth"]["ball_centers"][0], np.float32).reshape(1, 1, 2)
    expected = cv.perspectiveTransform(ball, homography)[0, 0]
    return float(np.hypot(shot["x_mm"] - expected[0], shot["y_mm"] - expected[1]))


def _ball_jitter(frames, report, truth, indexes):
    true = np.asarray(truth["ball_centers"][0], dtype=float)
    errors = []
    for index in indexes:
        ball = _detect_ball(frames[index], 140, 80)
        if ball is None:
            continue
        errors.append(float(np.hypot(ball["x"] - true[0], ball["y"] - true[1])))
    lock = (
        None if not report["shots"] else np.asarray(report["shots"][0]["ball_lock_px"], dtype=float)
    )
    locked = None if lock is None else float(np.linalg.norm(lock - true))
    return _rms(errors), locked


def _near_ball_retention():
    image = np.full((120, 160), 12, np.uint8)
    ball = {"x": 80.0, "y": 60.0, "radius": 10.0}
    cv.circle(image, (80, 60), 10, 180, -1)
    cv.circle(image, (92, 60), 2, 255, -1)
    for centre in ((40, 30), (50, 30), (45, 48)):
        cv.circle(image, centre, 2, 255, -1)
    return {
        "legacy": len(marker_points(image, ball, mask_radius_margin=2) or []),
        "candidate": len(marker_points(image, ball, mask_radius_margin=None) or []),
    }
