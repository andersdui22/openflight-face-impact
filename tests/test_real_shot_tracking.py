"""Synthetic before/after checks for image-plane shot tracking.

These fixtures are generated in memory. They are not golf recordings and
they do not establish physical face-impact accuracy.
"""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera import real_shot_tracking
from openflight.camera.real_shot_marker_profile import contact_marker_window
from openflight.camera.real_shot_tracking import (
    RealShotTracker,
    _shot_ball,
    measure_synthetic_sequence,
    synthetic_two_shot_sequence,
)
from openflight.camera.recording_observations import analyze_recording


def test_live_prepared_ball_results_produce_the_same_complete_report():
    ordinary, prepared = RealShotTracker(), RealShotTracker()
    images = synthetic_two_shot_sequence()["frames"]
    for index, image in enumerate(images):
        duplicate = index in (3, 23)
        localization = _shot_ball(image, prepared.ball_threshold, prepared.ball_minimum_area)
        ordinary.observe_image(image, index, duplicate=duplicate)
        prepared.observe_image(image, index, duplicate=duplicate, localized_ball=localization)
    assert prepared.report() == ordinary.report()
    assert len(prepared.report()["shots"]) == 2


@pytest.mark.parametrize("markers", [None, 4, 5])
def test_contact_window_only_extraction_preserves_target_shot(monkeypatch, markers):
    scene = synthetic_two_shot_sequence()
    images = [im.copy() for im in scene["frames"]]
    reference = scene["truth"]["marker_quads"][0].tolist()
    if markers == 5:
        reference.append([79, 32])
        for index, image in enumerate(images):
            cv.circle(image, (round(79 + 0.35 * index), 32), 2, 255, -1)
    config = {"club_profile": {"club": "fixture", "reference_px": reference}} if markers else {}
    full, local = RealShotTracker(**config), RealShotTracker(**config)
    for index, image in enumerate(images):
        full.observe_image(image, index)
    target = full.report()["shots"][0]
    first, last = contact_marker_window(target["departure_bracket_indexes"])
    extract = real_shot_tracking._marker_observations
    evaluated = []

    def observe(*args, **kwargs):
        evaluated.append(True)
        return extract(*args, **kwargs)

    monkeypatch.setattr(real_shot_tracking, "_marker_observations", observe)
    for index, image in enumerate(images):
        local.observe_image(image, index, detect_clubhead=(first if markers else 0) <= index <= last)
    assert local.report()["shots"][0] == target
    assert len(evaluated) == last - (first if markers else 0) + 1
    assert len(evaluated) < len(images)


def test_synthetic_tracker_improves_legacy_diagnostics_without_physical_claim():
    sequence = synthetic_two_shot_sequence()
    report, metrics = measure_synthetic_sequence(sequence)

    assert sequence["evidence_class"] == "synthetic"
    assert report["physically_validated"] is False
    assert report["sensor_exposure_known"] is False
    assert metrics["legacy_confirmed_departures"] == 1
    assert metrics["candidate_confirmed_departures"] == 2
    assert metrics["legacy_departure_error_frames"] > 1.5
    assert metrics["candidate_departure_error_frames"] < 0.5
    assert metrics["candidate_second_shot_error_frames"] < 0.5
    assert len(metrics["legacy_clubhead_generations"]) > 1
    assert metrics["candidate_clubhead_generations"] == [1]
    assert metrics["candidate_ball_lock_error_px"] < metrics["legacy_ball_jitter_px"]
    assert metrics["candidate_near_ball_markers"] > metrics["legacy_near_ball_markers"]
    assert metrics["shot_coordinate_status"][0] == "explicit_face_model_mm"
    assert metrics["shot_coordinate_status"][1] == "outside_marker_quadrilateral"
    shot = report["shots"][0]
    assert shot["x_mm"] is not None and abs(shot["x_mm"]) < 22
    assert metrics["legacy_face_mm"] is None
    assert metrics["first_shot_mm_error"] < 1.5
    assert shot["calibration_id"] is None
    assert shot["sensor_exposure_timestamp"] is None


def test_recording_analysis_keeps_legacy_fields_and_adds_real_shots_on_request():
    sequence = synthetic_two_shot_sequence()
    payload = b"".join(frame.tobytes() for frame in sequence["frames"])
    entries = []
    offset = 0
    for index, frame in enumerate(sequence["frames"]):
        size = frame.nbytes
        entries.append(
            {
                "index": index,
                "offset": offset,
                "size": size,
                "sha256": _sha(frame.tobytes()),
                "host_timestamp_ns": index * 1_000_000,
                "driver_sample": {"delivery_sequence": index + 1},
            }
        )
        offset += size
    from io import BytesIO

    manifest = {
        "id": "synthetic-i1",
        "state": "complete",
        "app_sha": "synthetic",
        "mode": {"width": 160, "height": 120, "pixel_format": "GRAY8"},
        "frames": entries,
        "result": {},
    }
    default = analyze_recording(BytesIO(payload), manifest, 140, 80, 4)
    tracked = analyze_recording(
        BytesIO(payload),
        manifest,
        140,
        80,
        4,
        include_real_shot_tracking=True,
        face_corners_mm=sequence["face_corners_mm"],
    )
    assert "real_shot_tracking" not in default
    assert default["departure_observed_index"] == tracked["departure_observed_index"]
    assert len(tracked["real_shot_tracking"]["shots"]) == 2
    assert tracked["real_shot_tracking"]["evidence_class"] == "unverified_image_sequence"
    assert np.isfinite(tracked["real_shot_tracking"]["shots"][0]["contact_frame_estimate"])


def _sha(payload):
    from hashlib import sha256

    return sha256(payload).hexdigest()


def test_ball_departure_across_missing_frames_has_a_bracket_but_no_contact_point():
    frames = synthetic_two_shot_sequence()["frames"]
    tracker = RealShotTracker()
    for index, frame in enumerate(frames[:17]):
        tracker.observe_image(np.zeros_like(frame) if 10 <= index <= 12 else frame, index)

    shot, = tracker.report()["shots"]
    assert shot["departure_confirmed_index"] == 14
    assert shot["departure_bracket_indexes"] == [9, 13]
    assert shot["contact_frame_estimate"] is None
    assert shot["coordinate_frame_index"] is None
    assert shot["coordinate_status"] == "unavailable"
    assert shot["marker_positions_px"] is None


def test_dim_fragmented_ball_is_tracked_with_dashboard_defaults():
    tracker = RealShotTracker(ball_threshold=220, ball_minimum_area=200, marker_threshold=100)
    for index, x in enumerate([25, 25, 25, 25, 35, 54, 72]):
        image = np.zeros((96, 128), np.uint8)
        cv.circle(image, (x, 45), 8, 118, -1)
        image[38:53, x] = 45
        tracker.observe_image(image, index)

    shot, = tracker.report()["shots"]
    assert shot["departure_bracket_indexes"] == [3, 4]
    assert shot["departure_confirmed_index"] == 5
    assert shot["coordinate_status"] == "unavailable"


def test_repeated_marker_estimates_are_not_used_as_observed_contact_geometry():
    tracker = RealShotTracker()
    for index, ball_x in enumerate([40, 40, 40, 40, 48, 56]):
        image = np.zeros((96, 128), np.uint8)
        cv.circle(image, (ball_x, 50), 8, 180, -1)
        if index < 3:
            for point in [(20, 25), (67, 24), (15, 74), (62, 69)]:
                cv.circle(image, point, 2, 255, -1)
        tracker.observe_image(image, index)

    shot, = tracker.report()["shots"]
    assert shot["departure_bracket_indexes"] == [3, 4]
    assert shot["marker_positions_px"] is None
    assert shot["face_u"] is None

def test_dim_marker_recovery_keeps_ball_fragments_out_of_the_candidates():
    tracker = RealShotTracker(ball_threshold=220, ball_minimum_area=200, marker_threshold=100)
    image = np.zeros((96, 128), np.uint8)
    cv.circle(image, (70, 50), 8, 118, -1)
    cv.circle(image, (30, 20), 2, 255, -1)
    cv.circle(image, (55, 20), 2, 80, -1)
    cv.circle(image, (30, 42), 2, 80, -1)
    tracker.observe_image(image, 0)
    frame, = tracker.report()["frames"]
    assert sorted(frame["marker_candidates_px"]) == [[30.0, 20.0], [30.0, 42.0], [55.0, 20.0]]
    assert frame["clubhead_center_px"] is None


def test_compact_blurred_dot_survives_roundness_filter():
    tracker = RealShotTracker(marker_threshold=100)
    raster = np.zeros((96, 128), np.uint8)
    cv.line(raster, (29, 21), (33, 25), 210, 2)
    cv.circle(raster, (65, 24), 2, 255, -1)
    tracker.observe_image(raster, 0)
    frame, = tracker.report()["frames"]
    assert len(frame["marker_candidates_px"]) == 2


def test_contact_neighborhood_reacquires_partial_geometry_without_promoting_estimates():
    tracker = RealShotTracker()
    for index, ball_x in enumerate([20, 20, 20, 20, 30, 45, 59, 73]):
        raster = np.zeros((160, 160), np.uint8)
        cv.circle(raster, (ball_x, 35), 8, 180, -1)
        if index >= 3:
            for j, (x, y) in enumerate([(55, 59), (95, 73), (52, 86), (92, 83)]):
                if index in (3, 5) and j == 3 or index == 4 and j >= 2:
                    continue
                cv.circle(raster, (x + index, y + 3 * index), 2, 255, -1)
        tracker.observe_image(raster, index)
    shot, = tracker.report()["shots"]
    assert shot["marker_positions_px"] is None
    local = shot["local_clubhead"]
    assert local["anchor_index"] == 6
    pre = next(frame for frame in local["frames"] if frame["index"] == 3)
    assert pre["status"] == "matched_partial"
    assert sum(pre["observed"]) == 3
    assert pre["image_plane_center_px"] is not None
    contact = next(frame for frame in local["frames"] if frame["index"] == 4)
    assert contact["image_plane_center_px"] is None


def test_repeated_delivery_is_not_independent_ball_evidence():
    tracker = RealShotTracker()
    address = np.zeros((96, 128), np.uint8)
    cv.circle(address, (35, 38), 8, 180, -1)
    tracker.observe_image(address, 0)
    tracker.observe_image(address, 1, duplicate=True)
    tracker.observe_image(address, 2, duplicate=True)
    assert tracker.lock is None
    assert tracker.report()["frames"][2]["clubhead_status"] == "duplicate"


def test_local_match_drops_only_the_weak_extra_when_ball_hides_a_marker():
    from openflight.camera.real_shot_tracking import _local_clubhead

    anchor = [[30, 20], [70, 31], [29, 42], [68, 43]]
    strong = [[34, 50], [74, 61], [72, 73]]
    ball = {"x": 36, "y": 72, "radius": 9}
    frames = [
        {"index": 10, "marker_candidates_px": anchor, "ball": None},
        {
            "index": 11, "marker_candidates_px": strong + [[41, 47]],
            "marker_strong_candidates_px": strong, "ball": ball,
        },
    ]
    match = _local_clubhead(frames, [10, 11])["frames"][1]
    assert match["status"] == "matched_partial"
    assert match["observed"] == [True, True, False, True]
    assert match["candidate_policy"] == "strong_subset_ball_overlap"
    frames[1]["ball"] = None
    rejected = _local_clubhead(frames, [10, 11])["frames"][1]
    assert rejected["status"] not in {"matched_full", "matched_partial"}


def test_contact_pose_estimate_requires_adjacent_cospatial_marker_evidence():
    from openflight.camera.real_shot_tracking import _contact_pose

    shot = {"departure_bracket_indexes": [9, 10], "contact_frame_estimate": 9.25}
    local = {"frames": [
        {"index": 9, "image_plane_center_px": [20, 40], "angle_relative_to_anchor_deg": 179,
         "observed": [True, True, True, True]},
        {"index": 10, "image_plane_center_px": [40, 60], "angle_relative_to_anchor_deg": -179,
         "observed": [True, True, False, True]},
    ]}
    pose = _contact_pose(shot, local)
    assert pose["status"] == "estimated_image_plane"
    assert pose["estimate"]["center_px"] == [25, 45]
    assert pose["estimate"]["angle_relative_to_anchor_deg"] == 179.5
    assert pose["endpoints"][1]["observed"] == [True, True, False, True]
    assert pose["sensor_contact_time_known"] is False
    local["frames"][0]["observed"] = [True, False, True, True]
    assert _contact_pose(shot, local)["estimate"] is None
    local["frames"][0]["observed"] = [True, True, True, True]
    local["frames"][1]["index"] = 11
    shot["departure_bracket_indexes"] = [9, 11]
    assert _contact_pose(shot, local)["estimate"] is None


def test_five_dot_profile_tracks_visible_subset_without_any_complete_frame():
    from openflight.camera.real_shot_marker_profile import marker_profile, match_profile_window

    reference = [[20, 45], [64, 46], [18, 68], [67, 70], [42, 34]]
    profile = marker_profile({"club": "fixture driver", "reference_px": reference}, (160, 160))
    frames = []
    observed_slots = [(0, 1, 2, 4), (0, 1, 3, 4), (0, 3, 4)]
    for i, slots in enumerate(observed_slots):
        offset = np.array([3 * i, 19 * i])
        points = [(np.asarray(reference[n]) + offset).tolist() for n in slots]
        # An unrelated reflection must not be assigned to the remaining slots.
        points.append([115, 111])
        frames.append({"index": i, "marker_candidates_px": points})
    result = match_profile_window(frames, [0, 1], profile)
    for f, slots in zip(result["frames"], observed_slots):
        assert f["status"] == "matched_partial"
        assert [i for i, value in enumerate(f["observed"]) if value] == list(slots)
        assert [115, 111] not in f["positions_px"]


@pytest.mark.parametrize("count", (4, 5))
def test_full_distinct_profile_can_reacquire_after_a_stale_angle_but_not_invent_contact(count):
    from openflight.camera.real_shot_marker_profile import (
        GEOMETRIC_REACQUISITION,
        marker_profile,
        match_profile_window,
    )

    reference = np.asarray([[25, 30], [73, 38], [15, 59], [82, 77], [52, 18]][:count], dtype=float)
    transformed = (reference - reference.mean(axis=0)) @ np.array([[0, 1], [-1, 0]]) + [115, 111]
    profile = marker_profile({"club": "fixture rapid club", "reference_px": reference.tolist()}, (220, 220))
    frames = [
        {"index": 10, "marker_candidates_px": reference.tolist()},
        {"index": 11, "marker_candidates_px": transformed[::-1].tolist()},
    ]
    matched = match_profile_window(frames, [10, 11], profile)
    endpoint = matched["frames"][1]
    assert endpoint["candidate_policy"] == GEOMETRIC_REACQUISITION
    assert endpoint["observed"] == [True] * count
    np.testing.assert_allclose(endpoint["positions_px"], transformed)
    pose = real_shot_tracking._contact_pose(
        {"departure_bracket_indexes": [10, 11], "contact_frame_estimate": 10.5},
        matched,
    )
    assert pose["estimate"] is None


def test_symmetric_missing_key_dot_cannot_create_unverified_identities():
    from openflight.camera.real_shot_marker_profile import marker_profile, match_profile_window

    reference = [[20, 30], [80, 30], [20, 50], [80, 50], [50, 20]]
    profile = marker_profile({"club": "symmetry fixture", "reference_px": reference}, (160, 160))
    frames = [{"index": 1, "marker_candidates_px": reference[:4]}]
    result = match_profile_window(frames, [1, 2], profile)
    assert result["anchor_index"] is None
    assert result["frames"][0]["status"] == "ambiguous"
    assert not result["frames"][0]["observed"]


def test_existing_four_dot_profile_can_be_selected():
    from openflight.camera.real_shot_marker_profile import marker_profile, match_profile_window

    reference = [[22, 30], [77, 34], [17, 58], [71, 62]]
    reference[-1][1] = 67
    profile = marker_profile({"club": "fixture iron", "reference_px": reference}, (160, 160))
    result = match_profile_window([{"index": 3, "marker_candidates_px": reference}], [3, 4], profile)
    assert result["marker_count"] == 4
    assert result["frames"][0]["observed"] == [True] * 4


def test_five_dot_image_replay_uses_the_center_key_without_requiring_all_five():
    from openflight.camera.real_shot_marker_profile import marker_profile

    reference = [[18, 30], [65, 30], [17, 47], [65, 51], [42, 20]]
    profile = marker_profile({"club": "fixture driver", "reference_px": reference}, (180, 160))
    tracker = RealShotTracker(club_profile=profile)
    for i, ball_x in enumerate([20, 20, 20, 20, 32, 46, 61]):
        frame = np.zeros((160, 180), np.uint8)
        cv.circle(frame, (ball_x, 115), 9, 180, -1)
        if i >= 2:
            for n, (x, y) in enumerate(reference):
                if n != (2 if i < 4 else 3):
                    cv.circle(frame, (x + 3 * i, y + 3 * i), 2, 255, -1)
            cv.circle(frame, (140, 50), 2, 230, -1)
        tracker.observe_image(frame, i)
    shot, = tracker.report()["shots"]
    assert shot["departure_bracket_indexes"] == [3, 4]
    local = shot["local_clubhead"]
    assert local["marker_ids"] == ["M1", "M2", "M3", "M4", "M5"]
    before, after = shot["contact_pose_2d"]["endpoints"]
    assert before["observed"] == [True, True, False, True, True]
    assert after["observed"] == [True, True, True, False, True]
    assert shot["contact_pose_2d"]["estimate"] is not None
    assert shot["x_mm"] is None and shot["y_mm"] is None


def test_profile_reports_weak_pixels_separately_and_requires_three_strong_observations():
    from openflight.camera.real_shot_marker_profile import marker_profile, match_profile_window

    ref = [[22, 30], [77, 34], [17, 58], [71, 67], [47, 21]]
    profile = marker_profile({"club": "fixture driver", "reference_px": ref}, (160, 160))
    frame = {"index": 1, "marker_candidates_px": ref, "marker_strong_candidates_px": ref[:3]}
    match = match_profile_window([frame], [1, 2], profile)["frames"][0]
    assert match["marker_evidence"] == ["observed"] * 3 + ["weak_observed"] * 2
    frame["marker_strong_candidates_px"] = ref[:2]
    no_pose = match_profile_window([frame], [1, 2], profile)["frames"][0]
    assert no_pose["image_plane_center_px"] is None


def test_profile_reuses_component_extractions_only_within_one_frame(monkeypatch):
    from openflight.camera import real_shot_tracking
    from openflight.camera.real_shot_marker_profile import marker_profile

    source = real_shot_tracking._isolated_marker_components
    levels = []

    def extraction(image, excluded_ball, level):
        levels.append(level)
        return source(image, excluded_ball, level)

    monkeypatch.setattr(real_shot_tracking, "_isolated_marker_components", extraction)
    reference = [[30, 20], [58, 21], [52, 48], [31, 42]]
    profile = marker_profile({"club": "fixture iron", "reference_px": reference}, (120, 100))
    tracker = RealShotTracker(club_profile=profile)
    image = np.zeros((100, 120), np.uint8)
    for index, dx in enumerate([0, 7]):
        image.fill(0)
        cv.circle(image, (30 + dx, 20), 2, 255, -1)
        cv.circle(image, (55 + dx, 20), 2, 135, -1)
        cv.circle(image, (30 + dx, 42), 2, 120, -1)
        tracker.observe_image(image, index)
        assert levels == [200, 140, 110] * (index + 1)
        result = tracker.frames[-1]
        assert [30.0 + dx, 20.0] in result["marker_strong_candidates_px"]
        assert [55.0 + dx, 20.0] in result["marker_candidates_px"]
        assert [55.0 + dx, 20.0] not in result["marker_strong_candidates_px"]
    tracker.observe_image(image, 2, duplicate=True)
    assert levels == [200, 140, 110] * 2
    assert tracker.frames[-1]["marker_candidates_px"] is None


def test_profiled_marker_extraction_keeps_strong_candidates_when_weak_tier_is_crowded():
    from openflight.camera.real_shot_tracking import _profile_candidates

    strong = [[5, 6], [14, 8], [31, 11], [10, 22], [28, 27]]
    weak = [[50, 11], [73, 52], [16, 49], [68, 23], [12, 72]]

    def components(threshold):
        return strong if threshold == 100 else [*strong, *weak]

    points, reliable = _profile_candidates(100, strong, strong, components)
    assert points == reliable == strong
    assert _profile_candidates(100, strong[:3], strong[:3],
                               lambda level: strong[:3] if level == 100 else [*strong[:3], *weak, [79, 56]]) == (None, None)


def test_profiled_marker_extraction_never_guesses_subset_when_strong_tier_is_crowded():
    from openflight.camera.real_shot_tracking import _profile_candidates

    strong = [[5 + index * 6, 6] for index in range(9)]
    assert _profile_candidates(100, strong[:5], strong[:5], lambda _level: strong) == (None, None)


def test_profiled_match_preserves_five_observed_identities_despite_weak_clutter():
    from openflight.camera.real_shot_marker_profile import match_profile_window
    from openflight.camera.real_shot_tracking import _marker_observations

    reference = np.array([[18, 35], [60, 42], [15, 70], [67, 75], [39, 25]])
    rows = []
    for index, shift in [(10, (0, 0)), (11, (7, -3))]:
        raster = np.zeros((120, 160), dtype=np.uint8)
        for point in reference + shift:
            cv.circle(raster, tuple(point), 2, 245, -1)
        for point in [(93, 18), (108, 61), (135, 23), (110, 82), (142, 72), (80, 95)]:
            cv.circle(raster, point, 2, 75, -1)
        candidates, strong = _marker_observations(raster, None, 100, use_profile=True)
        rows.append({"index": index, "marker_candidates_px": candidates, "marker_strong_candidates_px": strong})
    tracked = match_profile_window(rows, [10, 11], {"club": "Synthetic iron", "reference_px": reference.tolist()})
    assert len(tracked["marker_ids"]) == 5
    for frame, shift in zip(tracked["frames"], [(0, 0), (7, -3)], strict=True):
        assert frame["status"] == "matched_full"
        assert frame["observed"] == [True] * 5
        np.testing.assert_allclose(frame["positions_px"], reference + shift, atol=0.1)


@pytest.mark.parametrize("interruption", ["unobserved_ball", "missing_frame"])
def test_address_lock_does_not_accumulate_stale_samples_across_a_gap(interruption):
    frames = synthetic_two_shot_sequence()["frames"]
    tracker = RealShotTracker()
    for index in (0, 1):
        tracker.observe_image(frames[index], index, detect_clubhead=False)
    assert tracker.phase == "seeking"
    if interruption == "unobserved_ball":
        tracker.observe_image(np.zeros_like(frames[2]), 2, detect_clubhead=False)
    for index in (3, 4):
        tracker.observe_image(frames[index], index, detect_clubhead=False)
        assert tracker.phase == "seeking"
    tracker.observe_image(frames[5], 5, detect_clubhead=False)
    assert tracker.phase == "locked"


def test_repeated_delivery_does_not_reset_or_count_towards_an_address_lock():
    frames = synthetic_two_shot_sequence()["frames"]
    tracker = RealShotTracker()
    for index in (0, 1):
        tracker.observe_image(frames[index], index, detect_clubhead=False)
    tracker.observe_image(frames[1], 2, duplicate=True, detect_clubhead=False)
    assert tracker.phase == "seeking"
    tracker.observe_image(frames[3], 3, detect_clubhead=False)
    assert tracker.phase == "locked"


def test_slow_raster_drift_cannot_drag_address_lock_before_a_fast_transition():
    tracker = RealShotTracker()
    centers = [41, 42, 43, 44, 45, 46, 61, 75, None, 50, 51, 49, 50, 64, 78]
    for index, center in enumerate(centers):
        image = np.full((120, 160), 12, dtype=np.uint8)
        if center is not None:
            cv.circle(image, (center, 72), 10, 180, -1)
        tracker.observe_image(image, index, detect_clubhead=False)

    # Repeated small shifts cannot redefine where the original stationary ball
    # was. A subsequent compact address still rearms and registers normally.
    assert [shot["departure_bracket_indexes"] for shot in tracker.report()["shots"]] == [[12, 13]]


def test_address_return_after_unobserved_ball_needs_a_new_lock():
    tracker = RealShotTracker()
    # First a stable ball is hidden. One glimpse back at the address cannot
    # corroborate the next two moving shapes. A later fresh address may rearm.
    centers = [40, 41, 39, 40, None, None, 40, 57, 73, None, 49, 50, 49, 50, 65, 81]
    for index, center in enumerate(centers):
        image = np.full((120, 160), 12, dtype=np.uint8)
        if center is not None:
            cv.circle(image, (center, 72), 10, 180, -1)
        tracker.observe_image(image, index, detect_clubhead=False)

    assert [shot["departure_bracket_indexes"] for shot in tracker.report()["shots"]] == [[13, 14]]


@pytest.mark.parametrize("old_address", [False, True])
def test_same_center_with_disagreeing_apparent_ball_sizes_does_not_authorize_departure(old_address):
    tracker = RealShotTracker()
    stationary = [(40, 10)] * 3 if old_address else []
    # The first observations are individually plausible circular detections;
    # their substantially different radii do not describe one stationary ball.
    observations = stationary + [(40, 20), (40, 8), (40, 20), (59, 10), (77, 10)]
    observations += [(None, 0)] * 7
    start = len(observations)
    observations += [(50, 10), (51, 10), (50, 10), (50, 10), (66, 10), (81, 10)]
    for index, (center, radius) in enumerate(observations):
        image = np.full((120, 160), 12, dtype=np.uint8)
        if center is not None:
            cv.circle(image, (center, 72), radius, 180, -1)
        tracker.observe_image(image, index, detect_clubhead=False)
    assert [shot["departure_bracket_indexes"] for shot in tracker.report()["shots"]] == [[start + 3, start + 4]]


@pytest.mark.parametrize("count", (4, 5))
def test_unique_full_geometry_can_overrule_a_plausible_but_wrong_continuity_fit(count):
    from openflight.camera.real_shot_marker_profile import (
        GEOMETRIC_REACQUISITION,
        _fit_profile,
        marker_profile,
        match_profile_window,
    )
    from openflight.camera.real_shot_tracking import _contact_pose

    reference = np.array([[20, 30], [70, 30], [72, 58], [20, 58], [45, 44]], dtype=float)[:count]
    observed = -(reference - reference.mean(axis=0)) + [90, 100]
    same_angle_alias, _ = _fit_profile(reference.tolist(), observed.tolist(), 0)
    assert same_angle_alias["status"] == "matched_full"
    assert 0.75 < same_angle_alias["match_residual_px"] <= 2.0
    assert same_angle_alias["positions_px"] != observed.tolist()
    profile = marker_profile({"club": "fixture rapid club", "reference_px": reference.tolist()}, (200, 200))
    rows = [
        {"index": 8, "marker_candidates_px": reference.tolist()},
        {"index": 9, "marker_candidates_px": observed[::-1].tolist()},
    ]
    match = match_profile_window(rows, [8, 9], profile)
    current = match["frames"][1]
    assert current["candidate_policy"] == GEOMETRIC_REACQUISITION
    assert current["positions_px"] == observed.tolist()
    assert _contact_pose({"departure_bracket_indexes": [8, 9], "contact_frame_estimate": 8.5}, match)[
        "estimate"
    ] is None


def test_profiled_match_uses_strict_centroid_not_nearby_weak_centroid_as_observed():
    from openflight.camera.real_shot_tracking import _profile_candidates

    strong = [[5, 6], [14, 8], [31, 11], [10, 22]]
    weak_center, strict_center = [29, 27], [28, 27]
    tier = [*strong, strict_center]

    def components(threshold):
        return tier if threshold == 100 else [*strong, weak_center]

    points, reliable = _profile_candidates(100, [*strong, weak_center], strong, components)
    assert points == reliable == tier
    assert weak_center not in reliable


def test_profiled_match_never_promotes_a_weak_centroid_between_two_strict_centroids():
    from openflight.camera.real_shot_tracking import _profile_candidates

    strong = [[5, 6], [14, 8], [31, 11], [10, 22]]
    weak = [29, 27]

    def components(threshold):
        return [*strong, [28, 27], [30, 27]] if threshold == 100 else [*strong, weak]

    points, reliable = _profile_candidates(100, [*strong, weak], strong, components)
    assert points == [*strong, weak]
    assert reliable == strong


def test_profiled_match_prefers_four_strong_pixels_over_a_dim_full_rotation_alias():
    from openflight.camera.real_shot_marker_profile import match_profile_window
    from openflight.camera.real_shot_tracking import _marker_observations

    reference = [(55, 54), (76, 56), (76, 76), (55, 76), (61, 59)]
    image = np.zeros((160, 160), np.uint8)
    for slot in (0, 2, 3, 4):
        cv.circle(image, reference[slot], 1, 250, -1)
    for point in [(78, 53), (73, 60)]:
        cv.circle(image, point, 1, 130, -1)
    points, strong = _marker_observations(image, None, 200, use_profile=True)
    assert len(points) == 6 and len(strong) == 4
    frame = {"index": 10, "marker_candidates_px": points, "marker_strong_candidates_px": strong}
    profile = {"club": "fixture curved face", "reference_px": reference}
    fit = match_profile_window([frame], [10, 11], profile)["frames"][0]
    assert fit["status"] == "matched_partial"
    assert fit["marker_evidence"] == ["observed", "estimated", "observed", "observed", "observed"]
    assert fit["angle_relative_to_anchor_deg"] == pytest.approx(0.)
    assert all(fit["positions_px"][slot] == list(reference[slot]) for slot in (0, 2, 3, 4))
