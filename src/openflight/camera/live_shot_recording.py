"""Live shot registration with a bounded in-memory window and optional diagnostic clips."""

from collections import deque
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from hashlib import blake2b, sha256
from math import hypot
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
from time import perf_counter_ns
from uuid import uuid4

from .live_address_ball import stationary_ball_contradicts_departure
from .live_ball_occlusion import unsupported_ball_occlusion
from .live_contact_evidence_summary import (
    add_withheld_native_address_review,
    add_withheld_optical_review,
    saved_tracking_trace,
    summarize_contact_evidence,
)
from .live_processing_diagnostics import LiveProcessingDiagnostics
from .live_run_diagnostics import LiveRunDiagnostics
from .real_shot_live_optical import MIN_OPTICAL_RIM_RADIUS_PX
from .real_shot_marker_profile import contact_marker_window
from .real_shot_tracking import VERSION, RealShotTracker, _distance, _shot_ball

_WINDOW_BYTES = 48 * 1024**2
_QUEUE_BYTES = 12 * 1024**2
_MAX_PRETRIGGER_RESERVE = 12


def _metric_blockers(profile, estimate, bracket):
    if bracket[1] != bracket[0] + 1:
        return ["non_adjacent_departure_frames"], "Departure endpoints are not adjacent frames"
    candidate = (profile or {}).get("calibration")
    blockers = [] if estimate is not None else ["insufficient_image_plane_tracking"]
    if candidate is None:
        blockers.append("no_camera_mode_calibration_candidate")
        reason = "No camera-matched calibration candidate is attached to the active club"
    elif not candidate.get("has_measured_geometry"):
        blockers.append("no_measured_club_geometry")
        reason = "The calibration candidate does not contain measured club geometry"
    else:
        blockers.append("unbound_physical_marker_geometry")
        reason = "The attached calibration is a candidate, not a verified live marker-to-face binding"
    blockers.extend(("no_observed_optical_ball_rim", "no_supported_contact_phase_model"))
    if estimate is None:
        reason = f"Insufficient image-plane tracking. {reason}"
    return blockers, reason


def _faint_gapped_candidate(report, shot, bracket):
    if (shot is None or bracket[1] == bracket[0] + 1
            or shot["ball_lock_radius_px"] >= MIN_OPTICAL_RIM_RADIUS_PX
            or shot["local_clubhead"]["anchor_index"] is not None):
        return False
    # A small fallback patch with no adjacent transition and no supported
    # local club match is an unconfirmed event, not an automatic saved shot.
    tracks = {
        row["index"]: row["ball_source"] for row in report["frames"] if row["index"] in bracket
    }
    return all(tracks.get(index) == "dim_ir" for index in bracket)


def _continued_gapped_ball_motion(report, shot, bracket):
    """Require a coherent outgoing ball instead of treating a missing observation as movement."""
    before, after = bracket
    if after == before + 1:
        return True
    if shot is None:
        return False
    indices = (before, after, after + 1, after + 2)
    observed = {
        row["index"]: row["ball"] for row in report["frames"]
        if row["index"] in indices and not row["duplicate"] and row["ball"] is not None
        and row["ball_source"] in ("configured", "dim_ir")
    }
    if any(index not in observed for index in indices):
        return False
    reference = shot["ball_lock_radius_px"]
    start, *outgoing = [observed[index] for index in indices]
    if reference <= 0 or any(not 0.6 <= row["radius"] / reference <= 1.65 for row in outgoing):
        return False
    dx, dy = outgoing[0]["x"] - start["x"], outgoing[0]["y"] - start["y"]
    separation = hypot(dx, dy)
    if separation < max(4., 0.8 * reference):
        return False
    dx, dy = dx / separation, dy / separation
    for left, right in zip(outgoing, outgoing[1:]):
        vx, vy = right["x"] - left["x"], right["y"] - left["y"]
        forward = vx * dx + vy * dy
        if forward < max(2., 0.35 * reference, 0.65 * hypot(vx, vy)):
            return False
    return True


def _address_ball_reappears_immediately(report, shot, bracket):
    """Reject an adjacent motion candidate contradicted by three fresh address observations."""
    if shot is None or bracket[1] != bracket[0] + 1:
        return False
    lock_x, lock_y = shot["ball_lock_px"]
    radius = shot["ball_lock_radius_px"]
    confirmed = shot["departure_confirmed_index"]
    return_frames = range(confirmed + 1, confirmed + 4)
    observed = {
        row["index"]: row["ball"] for row in report["frames"]
        if row["index"] in return_frames and not row["duplicate"]
        and row["ball_source"] == "configured" and row["ball"] is not None
    }
    return radius > 0 and len(observed) == len(return_frames) and all(
        0.8 <= ball["radius"] / radius <= 1.25
        and hypot(ball["x"] - lock_x, ball["y"] - lock_y) <= max(2.0, radius * 0.35)
        for ball in observed.values()
    )



def _alternate_ball_remains_at_address(report, shot, bracket):
    """Reject two oversized bright picks when the weaker address remains independently seen."""
    before, after = bracket
    confirmed = shot["departure_confirmed_index"]
    if after != before + 1 or confirmed != after + 1:
        return False
    radius = shot["ball_lock_radius_px"]
    if radius <= 0:
        return False
    rows = {
        row["index"]: row for row in report["frames"]
        if before <= row["index"] <= confirmed + 3 and not row["duplicate"] and row["ball"] is not None
    }
    if before not in rows or rows[before]["ball_source"] != "dim_ir":
        return False
    if not all(
        index in rows and rows[index]["ball_source"] == "configured"
        and rows[index]["ball"]["radius"] > 1.65 * radius
        for index in (after, confirmed)
    ):
        return False
    x, y = shot["ball_lock_px"]
    return sum(
        0.8 <= row["ball"]["radius"] / radius <= 1.25
        and hypot(row["ball"]["x"] - x, row["ball"]["y"] - y) <= max(2.0, radius * 0.35)
        for index, row in rows.items()
        if index > confirmed and row["ball_source"] in ("configured", "dim_ir")
    ) >= 2

def _rejection_reason(observations, report, shot, bracket):
    if shot is None:
        return "unconfirmed_replay_departure"
    if _faint_gapped_candidate(report, shot, bracket):
        return "unconfirmed_faint_event"
    if not _continued_gapped_ball_motion(report, shot, bracket):
        return "unconfirmed_continued_ball_motion"
    if (_address_ball_reappears_immediately(report, shot, bracket)
            or _alternate_ball_remains_at_address(report, shot, bracket)):
        return "ball_reappeared_at_address"
    if stationary_ball_contradicts_departure(observations, report, shot, bracket):
        return "ball_still_visible_at_address"
    if unsupported_ball_occlusion(observations, report, shot, bracket):
        return "unconfirmed_ball_occlusion"
    return None


class _BallOnlyTracker(RealShotTracker):
    """Reuse the offline ball lock and confirming motion without live club fitting."""

    def __init__(self, **options):
        super().__init__(**options)
        self._previous_address = None
        self._saw_absence = False

    def observe_ball(self, ball, index):
        """Feed one original localization and return only its departure bracket."""
        previous_lock = self.lock
        self._observe_ball(ball, index)
        self.samples = self.samples[-5:]
        self._previous_distinct_index = index
        if not self.shots:
            return None
        self._previous_address, self._saw_absence = previous_lock, False
        return self.shots.pop()["departure_bracket_indexes"]  # pylint: disable=unsubscriptable-object

    def _cooldown(self, ball):
        if ball is None:
            self._saw_absence = True
        old = self._previous_address
        if (self._saw_absence and old and ball
                and 0.8 <= ball["radius"] / old["radius"] <= 1.25
                and _distance(ball, old) <= max(2, old["radius"] * 0.75)):
            # An observed empty address followed by a plausible replacement still
            # needs the original three distinct stable samples before arming.
            self.phase = "seeking"
            return
        super()._cooldown(ball)


@dataclass(frozen=True)
class LiveClubChange:
    """Reviewed club inputs for a later address, independent of in-flight observations."""

    club_id: str | None
    calibration_id: str | None
    club_profile: dict | None
    metric_profile: object | None
    metric_profile_error: str | None
    club_label: str | None = None

    @property
    def label(self):
        """Use the verified geometry name or the independent training label."""
        return (self.club_profile or {}).get("club") or self.club_label


def _capture_window(request, capacity):
    if request is None:
        if capacity < 11:
            raise ValueError("This camera mode is too large for a bounded automatic shot recording")
        post = min(20, max(3, (capacity - 1) // 2), capacity - 8)
        return min(20, capacity - post - 1), post
    if not isinstance(request, dict) or set(request) != {"pre_frames", "post_frames"}:
        raise ValueError("The live recording window requires pre_frames and post_frames")
    pre, post = request["pre_frames"], request["post_frames"]
    valid_pre = isinstance(pre, int) and not isinstance(pre, bool) and 7 <= pre <= 120
    valid_post = isinstance(post, int) and not isinstance(post, bool) and 3 <= post <= 120
    if not valid_pre or not valid_post:
        raise ValueError("Set 7–120 frames before and 3–120 after confirmation")
    if pre + 1 + post > capacity:
        raise ValueError("The requested live window exceeds this camera mode's memory budget")
    return pre, post


def _delivery_number(sample):
    value = (sample or {}).get("delivery_sequence")
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


class _DeliveryAudit:
    """Track readout sequence before the live queue can drop a frame."""

    def __init__(self):
        self.previous = None
        self.comparable = 0
        self.unseen = 0
        self.discontinuities = 0
        self.nonforward = 0

    def observe(self, sample):
        sequence = _delivery_number(sample)
        if sample.get("discontinuity") is True:
            self.discontinuities += 1
            self.previous = None
        if sequence is None:
            self.previous = None
            return
        if self.previous is not None:
            delta = sequence - self.previous
            if delta > 0:
                self.comparable += 1
                self.unseen += delta - 1
            else:
                self.nonforward += 1
        self.previous = sequence


class LiveShotRecording:
    """Keep acquisition observation independent of full shot analysis and saving."""

    def __init__(self, metadata, size, *, observation, save_result, capture_window=None,
                 retain_window=None, retain_diagnostic=None):
        limits = {
            "threshold": (0, 254), "minimum_area": (25, 100_000), "marker_threshold": (0, 254),
        }
        for key, (low, high) in limits.items():
            value = observation.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                raise ValueError(f"Invalid live observation parameter: {key}")
        fps = metadata["requested_fps"]
        footprint = size + metadata["mode"]["width"] * metadata["mode"]["height"]
        capacity = _WINDOW_BYTES // footprint
        self.pre, self.post = _capture_window(capture_window, capacity)
        # Capture length must not change the duplicate-suppression observation horizon.
        prior_tail = max(3, min(capacity // 3, round(fps * 0.10)))
        digest_window = min(capacity - prior_tail, max(7, round(fps * 0.25)))
        self.metadata, self._save_result = metadata, save_result
        self._retain_window = retain_window
        self._retain_diagnostic = retain_diagnostic
        self._diagnostic_jobs = Queue(maxsize=1) if retain_diagnostic is not None else None
        self._diagnostic_missed = 0
        self._diagnostic_count = 0
        self._diagnostic_recording_ids = deque(maxlen=256)
        self._diagnostic_export_lock = Lock()
        self._diagnostic_error = None
        self.queue = Queue(maxsize=max(2, min(64, _QUEUE_BYTES // footprint)))
        # Bound retained media to one executing and one waiting shot window.
        self._analysis_jobs = Queue(maxsize=1)
        self._observer_finished = Event()
        self.analysis_backlog_rejections = 0
        self._delivery_audit = _DeliveryAudit()
        self._numbered_input_seen = False
        self._native_evidence_paused = False
        self._run_diagnostics = LiveRunDiagnostics()
        self._processing = LiveProcessingDiagnostics()
        self._observed = 0
        self._repeat_luma = 0
        self._interrupted_windows = 0
        self._overlapping_departures = 0
        self._detection_settings = {key: observation[key] for key in limits}
        self._ball_options = {"ball_threshold": observation["threshold"],
                              "ball_minimum_area": observation["minimum_area"]}
        self._club_options = {"marker_threshold": observation["marker_threshold"],
                              "club_profile": deepcopy(observation.get("club_profile"))}
        self._armed_club_label = (observation.get("club_profile") or {}).get("club") or metadata.get("club_label")
        self._armed_club_id = metadata["club_id"]
        self._armed_calibration_id = metadata["calibration_id"]
        self.run_id = uuid4().hex
        self._club_change_lock = Lock()
        self._club_change: tuple[int, LiveClubChange] | None = None
        self._metric_profile = observation.get("metric_profile")
        self._metric_profile_error = observation.get("metric_profile_error")
        self.stopped, self.finished = Event(), Event()
        self.confirmed_count = self.supported_impact_count = self.dropped_frames = self._offered = 0
        self.unconfirmed_ir_count = 0
        self.unconfirmed_motion_count = 0
        self._last_frame = -1
        # Extend only delayed-confirmation windows, using otherwise unused
        # storage from the existing per-window budget. Normal windows stay 41.
        spare = min(_MAX_PRETRIGGER_RESERVE, capacity - self.pre - self.post - 1)
        self._history = deque(maxlen=self.pre + 1 + spare)
        self._digests = deque(maxlen=digest_window)
        self._identical_luma_run = 0
        self._pending = None
        self._saving = False
        self.latest_shot = None
        self.error = None
        self._tracker = _BallOnlyTracker(**self._ball_options)
        self._analyzer = Thread(target=self._run_analysis, name="face-impact-live-shot-analysis", daemon=True)
        self._worker = Thread(target=self._run, name="face-impact-live-shot-detector", daemon=True)
        self._analyzer.start()
        self._worker.start()

    def offer(self, frame):
        """Called only by the camera reader; no image processing or disk I/O here."""
        if self.stopped.is_set():
            return
        index = self._offered
        self._offered += 1
        self._delivery_audit.observe(frame.driver_sample or {})
        try:
            self.queue.put_nowait((index, frame))
        except Full:
            self.dropped_frames += 1
            self._processing.detector_queue_peak = self.queue.maxsize

    def stop(self, error=None):
        """Disarm without blocking the camera reader."""
        if error is not None and self.error is None:
            self.error = error
        self.stopped.set()

    def queue_club_change(self, selection: LiveClubChange):
        """Accept a new reviewed club only for frames offered after this selection."""
        with self._club_change_lock:
            if self.stopped.is_set():
                raise ValueError("Automatic registration stopped before the club could be selected")
            self._club_change = (self._offered, replace(selection, club_profile=deepcopy(selection.club_profile)))

    def _apply_club_change(self, index):
        # The camera thread never takes this lock. A pending tail already
        # owns its prior address selection, independently of rearming.
        if self._club_change is None or self._tracker.phase != "seeking":
            return
        with self._club_change_lock:
            entry = self._club_change
            if entry is None or index < entry[0]:
                return
            _, selection = entry
            self._club_options["club_profile"] = selection.club_profile
            self._armed_club_id = selection.club_id
            self._armed_club_label = selection.label
            self._armed_calibration_id = selection.calibration_id
            self._metric_profile = selection.metric_profile
            self._metric_profile_error = selection.metric_profile_error
            self._club_change = None
        # A fresh address must accumulate its own frames under the new club.
        self._tracker = _BallOnlyTracker(**self._ball_options)
        self._history.clear()
        self._digests.clear()

    def _registration_stage(self):
        if self.stopped.is_set():
            return "error" if self.error else "stopped"
        if self._native_evidence_paused:
            return "waiting_for_camera_delivery_evidence"
        if self._pending is not None:
            return "collecting_departure_evidence"
        if self._saving:
            return "processing"
        tracker = self._tracker
        if tracker.phase == "cooldown":
            return "waiting_for_new_ball"
        if tracker.pending is not None:
            return "impact_candidate"
        if tracker.phase == "locked":
            return "ready_for_shot"
        if tracker.samples and tracker.missing == 0:
            return "ball_size_unstable" if tracker.address_size_unstable else "ball_detected"
        return "waiting_for_ball"

    def status(self):
        """Expose current acquisition, queued selection and the last committed result."""
        with self._club_change_lock:
            queued = self._club_change[1] if self._club_change and not self.stopped.is_set() else None
            club_state = {
                "run_id": self.run_id, "player_id": self.metadata["player_id"],
                "armed_club_id": self._armed_club_id, "armed_club_label": self._armed_club_label,
                "queued_club_id": queued.club_id if queued else None,
                "queued_club_label": queued.label if queued else None,
                "metric_profile_ready": self._metric_profile is not None,
                "metric_profile_error": self._metric_profile_error,
                "confirmed_count": self.confirmed_count,
                "supported_impact_count": self.supported_impact_count,
                "latest_shot": self.latest_shot,
            }
        phase = "collecting" if self._pending is not None else self._tracker.phase
        return {
            "state": ("error" if self.error else "stopped") if self.stopped.is_set()
            else "analyzing" if self._saving and phase == "seeking" else phase,
            "registration_stage": self._registration_stage(),
            "dropped_frames": self.dropped_frames,
            "capture_window": {"pre_frames": self.pre, "post_frames": self.post},
            "detection_settings": self._detection_settings.copy(),
            "retain_original_clips": self._retain_window is not None,
            "retain_candidate_diagnostics": self._retain_diagnostic is not None,
            "candidate_diagnostic_count": self._diagnostic_count,
            "candidate_diagnostic_missed": self._diagnostic_missed,
            "candidate_diagnostic_error": self._diagnostic_error,
            "input_diagnostics": {
                "offered_frames": self._offered, "queue_skipped_frames": self.dropped_frames,
                "observed_frames": self._observed, "repeated_luma_frames": self._repeat_luma,
                "comparable_sequence_pairs": self._delivery_audit.comparable,
                "unseen_delivery_numbers": self._delivery_audit.unseen,
                "driver_discontinuities": self._delivery_audit.discontinuities,
                "nonforward_sequences": self._delivery_audit.nonforward,
                "interrupted_windows": self._interrupted_windows,
                "overlapping_departures": self._overlapping_departures,
            },
            "processing_diagnostics": self._processing.snapshot(),
            "analysis_backlog_rejections": self.analysis_backlog_rejections,
            "unconfirmed_ir_count": self.unconfirmed_ir_count,
            "unconfirmed_motion_count": self.unconfirmed_motion_count,
            "identical_luma_run": self._identical_luma_run,
            "error": self.error,
            **club_state,
        }

    def diagnostics(self):
        """Snapshot current-run counters, with no shot coordinates, clips or user labels."""
        state = self.status()
        return {
            "schema": "openflight-live-run-diagnostics-v1",
            "run_id": self.run_id,
            "app_sha": self.metadata.get("app_sha"),
            "source": self.metadata["source"],
            "mode": self.metadata["mode"],
            "state": state["state"],
            "registration_stage": state["registration_stage"],
            "capture_window": state["capture_window"],
            "detection_settings": state["detection_settings"],
            "input_diagnostics": state["input_diagnostics"],
            "processing_diagnostics": state["processing_diagnostics"],
            "confirmed_count": state["confirmed_count"],
            "analysis_backlog_rejections": state["analysis_backlog_rejections"],
            "unconfirmed_ir_count": state["unconfirmed_ir_count"],
            "unconfirmed_motion_count": state["unconfirmed_motion_count"],
            "native_media_included": False,
            "candidate_diagnostic_recordings": self._diagnostic_count,
            "candidate_diagnostic_queue_skips": self._diagnostic_missed,
            "candidate_diagnostic_error": self._diagnostic_error,
            "sensor_timing_verified": False,
            **self._run_diagnostics.snapshot(),
        }

    def diagnostic_export_snapshot(self, include_originals):
        """Freeze only report data and retained recording identities for one ZIP request."""
        with self._diagnostic_export_lock:
            return self.diagnostics(), tuple(self._diagnostic_recording_ids) if include_originals else ()

    def _observe(self, index, frame):
        prior_sample = self._history[-1][1].driver_sample if self._history else None
        prior_sequence = _delivery_number(prior_sample)
        sample = frame.driver_sample or {}
        sequence = _delivery_number(sample)
        sequence_gap = (sequence is not None and prior_sequence is not None
                        and sequence != prior_sequence + 1)
        # Native counters lost mid-session cannot bridge the old lock into a
        # new window. Entirely unnumbered legacy streams remain image-only.
        unknown_in_native_run = self._numbered_input_seen and sequence is None
        pause_started = unknown_in_native_run and not self._native_evidence_paused
        new_numbered_run = bool(self._history) and sequence is not None and prior_sequence is None
        self._numbered_input_seen |= sequence is not None
        self._native_evidence_paused = unknown_in_native_run
        if (
            index != self._last_frame + 1 or sample.get("discontinuity") or sequence_gap
            or pause_started or new_numbered_run
        ):
            self._tracker = _BallOnlyTracker(**self._ball_options)
            if self._pending is not None:
                observations, bracket, confirmed, _ = self._pending
                self._capture_incomplete(observations, bracket, confirmed, "capture_window_interrupted", index)
                self._interrupted_windows += 1
                self._pending = None
            self._history.clear()
            self._digests.clear()
        self._last_frame = index
        self._apply_club_change(index)
        digest = blake2b(frame.image, digest_size=16).digest()
        duplicate = digest in self._digests
        self._identical_luma_run = (
            self._identical_luma_run + 1 if self._digests and digest == self._digests[-1] else 1
        )
        self._digests.append(digest)
        localization = (
            None if duplicate or self._native_evidence_paused else _shot_ball(
                frame.image, self._tracker.ball_threshold, self._tracker.ball_minimum_area,
            )
        )
        self._history.append((index, frame, duplicate, localization))
        self._observed += 1
        self._collect_tail(index)
        if localization is None:
            self._repeat_luma += int(duplicate)
            return
        bracket = self._tracker.observe_ball(localization[0], index)
        if bracket is None:
            return
        if self._pending is not None:
            self._capture_incomplete(self._history, bracket, index, "previous_window_still_collecting", index)
            self._overlapping_departures += 1
            return
        first = self._history[0][0]
        before, after = bracket
        if first <= before < after:
            selection = LiveClubChange(
                self._armed_club_id, self._armed_calibration_id, self._club_options["club_profile"],
                self._metric_profile, self._metric_profile_error, self._armed_club_label,
            )
            oldest_needed = index - self.pre
            if before < oldest_needed:
                # Replay must see the stable lead-in that established the
                # ball lock, not just the last distinct observation.
                oldest_needed = before - 4
            rows = [row for row in self._history if row[0] >= oldest_needed]
            self._pending = (rows, bracket, index, selection)
        else:
            self._capture_incomplete(self._history, bracket, index, "pretrigger_original_unavailable", index)

    def _capture_incomplete(self, prepared, bracket, confirmed, reason, index):
        self._run_diagnostics.record(reason, bracket, index)
        if self._diagnostic_jobs is not None and prepared:
            try:
                self._diagnostic_jobs.put_nowait((tuple(prepared), bracket, confirmed, reason, index))
            except Full:
                self._diagnostic_missed += 1

    def _collect_tail(self, index):
        if self._pending is None:
            return
        observations, bracket, confirmed, selection = self._pending
        observations.append(self._history[-1])
        if index == confirmed + self.post:
            self._pending = None
            try:
                self._analysis_jobs.put_nowait((observations, bracket, selection, confirmed))
            except Full:
                # Do not stop or rewind the camera observer to wait for analysis.
                self._capture_incomplete(observations, bracket, confirmed, "analysis_queue_busy", index)
                self.analysis_backlog_rejections += 1

    def _commit(self, prepared, bracket, selection, confirmed):
        started = perf_counter_ns() if self._retain_diagnostic is not None else None
        tracker = RealShotTracker(**self._ball_options, marker_threshold=self._club_options["marker_threshold"],
                                  club_profile=selection.club_profile)
        observations = []
        first_marker, last_marker = contact_marker_window(bracket)
        if selection.club_profile is None:
            last_marker = max(last_marker, confirmed)
        for index, frame, duplicate, localization in prepared:
            # The legacy contact payload can retain an earlier image-plane
            # tracker reference; named profiles only use the local bounds.
            markers_needed = index <= last_marker and (selection.club_profile is None or index >= first_marker)
            tracker.observe_image(
                frame.image, index, duplicate=duplicate, localized_ball=localization,
                detect_clubhead=markers_needed,
                delivery_sequence=(frame.driver_sample or {}).get("delivery_sequence"),
                delivery_discontinuity=(frame.driver_sample or {}).get("discontinuity"),
            )
            observations.append((index, frame, duplicate))
        report = tracker.report()
        shot = next((shot for shot in report["shots"]
                     if shot["departure_bracket_indexes"] == bracket), None)
        rejection = _rejection_reason(observations, report, shot, bracket)
        if rejection:
            self._run_diagnostics.record(rejection, bracket, observations[-1][0])
            if rejection == "unconfirmed_faint_event":
                self.unconfirmed_ir_count += 1
            else:
                self.unconfirmed_motion_count += 1
            if started is not None:
                self._retain_candidate_evidence(
                    observations, report, shot, bracket, confirmed, started, rejection, selection,
                )
            return
        pose = shot["contact_pose_2d"] if shot else None
        estimate = pose["estimate"] if pose else None
        blockers, reason = _metric_blockers(selection.club_profile, estimate, bracket)
        evidence = {
            "session_id": self.metadata["camera_session_id"],
            "shot_id": uuid4().hex,
            "player_id": self.metadata["player_id"], "club_id": selection.club_id,
            "calibration_id": selection.calibration_id, "algorithm_version": VERSION,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "detection_settings": self._detection_settings.copy(),
            "evidence_class": "unverified_image_sequence", "physically_validated": False,
            "departure_bracket_indexes": bracket, "sensor_exposure_timestamp": None,
            "contact_evidence": summarize_contact_evidence(
                observations, report, shot, bracket,
                metric_profile_ready=selection.metric_profile is not None,
            ),
            "image_plane_contact_estimate": estimate,
            "measurement_status": "withheld", "failure_reason": reason,
            "player_label": self.metadata.get("player_label"),
            "club_label": selection.label,
            "measurement_blockers": blockers,
            "x_mm": None, "y_mm": None, "confidence": None, "uncertainty_mm": None,
            "heel_toe_offset_mm": None, "high_low_offset_mm": None,
        }
        provenance = {
            "app_sha": self.metadata["app_sha"], "live_run_id": self.run_id, "source": (
                "media_foundation_live" if self.metadata["source"] == "native_camera_diagnostic"
                else "synthetic_camera_setup_fixture"
            ),
            "mode": self.metadata["mode"], "native_media_retained": False,
            "camera_settings": {
                "requested_fps": self.metadata.get("requested_fps"),
                "driver_controls": self.metadata.get("driver_controls"),
                "exposure_mode": self.metadata.get("exposure_mode"),
            },
            "tracking_trace": saved_tracking_trace(observations, report, shot),
            "analyzed_frame_count": len(observations),
            "analysis_window": {
                "configured_pre_frames": self.pre, "configured_post_frames": self.post,
                "first_frame_index": observations[0][0], "confirmation_frame_index": confirmed,
                "last_frame_index": observations[-1][0],
                "actual_pre_frames": confirmed - observations[0][0],
                "actual_post_frames": observations[-1][0] - confirmed,
            },
        }
        native_backend = self.metadata.get("identity", {}).get("backend") == "media_foundation"
        if selection.metric_profile_error:
            evidence.update(
                failure_reason=selection.metric_profile_error, measurement_blockers=["live_calibration_invalid"],
            )
        if selection.metric_profile is not None:
            from .real_shot_live_metric_profile import calibration_receipt

            provenance["calibration_inputs"] = calibration_receipt(selection.metric_profile)
            if shot is not None:
                _attach_live_estimate(
                    evidence, provenance, selection.metric_profile, (observations, report, shot),
                    native_media_foundation=native_backend,
                )
        if evidence["measurement_status"] == "withheld":
            add_withheld_optical_review(evidence["contact_evidence"], observations, report, shot)
            if native_backend:
                add_withheld_native_address_review(
                    evidence["contact_evidence"], observations, report, shot,
                )
        if self._retain_window is not None:
            self._retain_original_clip(observations, evidence, provenance, selection.metric_profile)
        saved = self._save_result(evidence, provenance)
        if started is not None:
            self._retain_candidate_evidence(
                observations, report, shot, bracket, confirmed, started, None, selection,
                shot_id=evidence["shot_id"],
            )
        with self._club_change_lock:
            self.latest_shot = {
                **saved, "recording_source": provenance["source"],
                **({"calibration_revision": selection.metric_profile.revision} if selection.metric_profile else {}),
            }
            self.confirmed_count += 1
            if saved.get("measurement_status") == "calibrated_input_estimate":
                self.supported_impact_count += 1

    def _retain_candidate_evidence(self, rows, report, shot, bracket, confirmed, started,
                                   rejection, selection, *, shot_id=None):
        trace = saved_tracking_trace(rows, report, shot)
        for out, frame in zip(trace["frames"], report["frames"], strict=True):
            out["marker_candidates_px"] = [
                [float(x), float(y)] for x, y in (frame.get("marker_candidates_px") or ())
            ]
        event = {
            "schema": "openflight-live-candidate-diagnostic-v1", "run_id": self.run_id,
            "decision": "rejected" if rejection else "accepted",
            "reason": rejection or "departure_confirmed", "live_shot_id": shot_id,
            "departure_bracket_indexes": bracket, "confirmation_frame_index": confirmed,
            "decision_frame_index": rows[-1][0],
            "analysis_wall_ns_before_diagnostic_write": perf_counter_ns() - started,
            "detection_settings": self._detection_settings.copy(), "algorithm_version": VERSION,
            "club_id": selection.club_id, "calibration_id": selection.calibration_id,
            "stages": ["stationary_ball_seen", "departure_candidate", "classified_after_window"],
            "tracking_trace": trace, "physically_validated": False, "sensor_exposure_timing_verified": False,
        }
        self._write_candidate_evidence(rows, event)

    def _retain_incomplete_evidence(self, prepared, bracket, confirmed, reason, decision_index):
        rows = [(index, frame, duplicate) for index, frame, duplicate, _ in prepared]
        frames = [
            {"index": index, "ball": localization[0], "ball_source": localization[1]}
            for index, _, duplicate, localization in prepared if not duplicate and localization is not None
        ]
        trace = saved_tracking_trace(rows, {"frames": frames}, None)
        for frame in trace["frames"]:
            frame["marker_analysis_performed"] = False
        self._write_candidate_evidence(rows, {
            "schema": "openflight-live-candidate-diagnostic-v1", "run_id": self.run_id,
            "decision": "not_analyzed", "reason": reason, "live_shot_id": None,
            "departure_bracket_indexes": bracket, "confirmation_frame_index": confirmed,
            "decision_frame_index": decision_index, "analysis_wall_ns_before_diagnostic_write": None,
            "detection_settings": self._detection_settings.copy(), "algorithm_version": VERSION,
            "stages": ["departure_candidate", "capture_or_analysis_unavailable"],
            "tracking_trace": trace, "physically_validated": False, "sensor_exposure_timing_verified": False,
        })

    def _write_candidate_evidence(self, rows, event):
        try:
            recording_id = self._retain_diagnostic(self.metadata, rows, event)
        except (ValueError, OSError) as exc:
            self._diagnostic_error = (str(exc) if not getattr(exc, "filename", None)
                                      else "Cannot store the diagnostic original clip")
        else:
            with self._diagnostic_export_lock:
                self._diagnostic_count += 1
                if recording_id:
                    self._diagnostic_recording_ids.append(recording_id)

    def _retain_original_clip(self, observations, evidence, provenance, metric_profile):
        event = {
            "live_shot_id": evidence["shot_id"], "analysis_window": provenance["analysis_window"],
            "departure_bracket_indexes": evidence["departure_bracket_indexes"],
            "calibration_id": evidence["calibration_id"], "algorithm_version": evidence["algorithm_version"],
            "club_id": evidence["club_id"], "club_label": evidence["club_label"],
            "measurement_status": evidence["measurement_status"], "failure_reason": evidence["failure_reason"],
            "detection_settings": evidence["detection_settings"],
            **({"replay_calibration_revision": metric_profile.revision} if metric_profile else {}),
        }
        try:
            recording_id = self._retain_window(self.metadata, observations, event)
        except (ValueError, OSError) as exc:
            evidence["replay_retention_error"] = str(exc) if not getattr(exc, "filename", None) else "Cannot store the original clip"
        else:
            evidence["replay_recording_id"] = recording_id
            provenance["native_media_retained"] = self.metadata["mode"]["pixel_format"] != "GRAY8"

    def _run_analysis(self):
        try:
            while True:
                try:
                    work = self._analysis_jobs.get(timeout=0.1)
                except Empty:
                    # Complete analysis always has priority over best-effort
                    # undiagnosed evidence. No extra storage in normal mode.
                    if self._diagnostic_jobs is not None:
                        try:
                            diagnostic = self._diagnostic_jobs.get_nowait()
                        except Empty:
                            pass
                        else:
                            self._retain_incomplete_evidence(*diagnostic)
                            del diagnostic
                            continue
                    if self._observer_finished.is_set() and self._analysis_jobs.empty():
                        break
                    continue
                self._saving = True
                started = perf_counter_ns()
                try:
                    self._commit(*work)
                finally:
                    self._processing.analysis_and_save.append(perf_counter_ns() - started)
                    self._saving = False
                    # Do not keep the previous window while waiting for the camera.
                    del work
        except Exception as error:
            self.stop(str(error))
        finally:
            self._observer_finished.wait()
            while not self._analysis_jobs.empty():
                self._analysis_jobs.get_nowait()
            if self._diagnostic_jobs is not None:
                while not self._diagnostic_jobs.empty():
                    self._diagnostic_jobs.get_nowait()
            self.finished.set()

    def _run(self):
        try:
            while not self.stopped.is_set():
                try:
                    index, frame = self.queue.get(timeout=0.1)
                except Empty:
                    continue
                self._processing.detector_queue_peak = max(
                    self._processing.detector_queue_peak,
                    min(self.queue.qsize() + 1, self.queue.maxsize),
                )
                started = perf_counter_ns()
                try:
                    self._observe(index, frame)
                finally:
                    self._processing.detector.append(perf_counter_ns() - started)
        except Exception as error:
            self.stop(str(error))
        finally:
            if self._pending is not None:
                observations, bracket, confirmed, _ = self._pending
                self._capture_incomplete(
                    observations, bracket, confirmed, "capture_ended_before_window_complete", self._last_frame,
                )
            self._pending = None
            self._history.clear()
            self._digests.clear()
            self._identical_luma_run = 0
            while not self.queue.empty():
                self.queue.get_nowait()
            self._observer_finished.set()


def _attach_live_estimate(evidence, provenance, profile, window, *, native_media_foundation=False):
    from .real_shot_live_metric import estimate_live_metric

    observations = window[0]
    try:
        metric = estimate_live_metric(
            profile, *window, native_media_foundation=native_media_foundation,
        )
    except ValueError as error:
        evidence.update(
            failure_reason=str(error), measurement_blockers=["unsupported_live_contact_evidence"],
        )
        return
    impact = metric["impact"]
    evidence.update(
        calibration_id=profile.revision, evidence_class="conditional_live_metric_estimate",
        measurement_status=metric["status"], failure_reason=None, measurement_blockers=[],
        x_mm=impact["x_mm"], y_mm=impact["y_mm"],
        heel_toe_offset_mm=impact["x_mm"], high_low_offset_mm=impact["y_mm"],
        live_metric=metric,
    )
    address_index = metric.get("address_rim_frame_index")
    support = metric.get("address_rim_support_frame_indexes", ())
    used_indexes = {*evidence["departure_bracket_indexes"], address_index, *support}
    selected = {i: sha256(frame.image).hexdigest() for i, frame, duplicate in observations
                if not duplicate and i in used_indexes}
    provenance.update(
        original_luma_sha256=[selected[i] for i in evidence["departure_bracket_indexes"]],
        contact_method=metric["hypothesis_method"],
    )
    if address_index is not None:
        provenance["address_rim_luma_sha256"] = selected[address_index]
    if support:
        provenance["address_rim_support_luma_sha256"] = [selected[index] for index in support]
