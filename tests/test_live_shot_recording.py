"""Live registration uses the camera consumer without writing media."""

from hashlib import sha256
from threading import Event
from time import monotonic, sleep

import numpy as np
import pytest

from openflight.camera import live_shot_recording, real_shot_tracking
from openflight.camera.live_shot_recording import LiveClubChange, LiveShotRecording
from openflight.camera.real_shot_tracking import synthetic_two_shot_sequence
from openflight.camera.triggered_buffer import CameraFrame


def _wait_for(check):
    deadline = monotonic() + 2
    while not check() and monotonic() < deadline:
        sleep(0.001)
    assert check()


def _frame(index, image, *, content_index=None):
    if content_index is not None:
        image = image.copy()
        image[0, 0] = content_index
    payload = image.tobytes() + bytes(image.size // 2)
    return CameraFrame(
        image=image, sensor_timestamp_ns=index, host_timestamp_ns=index, exposure_us=0,
        analogue_gain=0, sensor_timestamp_is_host_alias=True, native_payload=payload,
        driver_sample={"delivery_sequence": index + 1, "python_received_sha256": sha256(payload).hexdigest()},
    )


def _live(save=None, *, club_profile=None, window=(7, 3), retain=None, diagnostics=None):
    return LiveShotRecording({
        "mode": {"width": 160, "height": 120, "pixel_format": "NV12"},
        "requested_fps": 30, "camera_session_id": "session", "player_id": "player",
        "club_id": "iron", "calibration_id": None, "app_sha": "a" * 40,
        "source": "synthetic_camera_setup_fixture",
    }, 28_800, observation={
        "threshold": 140, "minimum_area": 80, "marker_threshold": 200, "club_profile": club_profile,
    },
       capture_window=dict(zip(("pre_frames", "post_frames"), window, strict=True)) if window else None,
       retain_window=retain, retain_diagnostic=diagnostics,
       save_result=save or (lambda evidence, _provenance: evidence))


def test_two_live_shots_rearm_and_commit_metadata_without_media(tmp_path):
    saved = []

    def store(evidence, provenance):
        saved.append((evidence, provenance))
        return evidence

    live = _live(store)
    frames = [_frame(index, image, content_index=index)
              for index, image in enumerate(synthetic_two_shot_sequence()["frames"])]
    try:
        for index, frame in enumerate(frames):
            live.offer(frame)
            if index == 18:
                _wait_for(lambda: live.confirmed_count == 1)
        _wait_for(lambda: live.confirmed_count == 2)
        assert live.status()["dropped_frames"] == 0
        assert live.status()["supported_impact_count"] == 0
        assert live.status()["latest_shot"] == {**saved[1][0], "recording_source": saved[1][1]["source"]}
        assert "recording_source" not in saved[1][0]
    finally:
        live.stop()
        assert live.finished.wait(2)
    assert len({evidence["shot_id"] for evidence, _ in saved}) == 2
    assert [row["departure_bracket_indexes"] for row, _ in saved] == [[9, 10], [36, 37]]
    for evidence, provenance in saved:
        assert evidence["session_id"] == "session"
        assert evidence["player_id"] == "player"
        assert evidence["club_id"] == "iron"
        assert evidence["measurement_status"] == "withheld"
        assert evidence["failure_reason"]
        assert evidence["x_mm"] is evidence["y_mm"] is None
        assert not evidence["physically_validated"]
        assert evidence["sensor_exposure_timestamp"] is None
        assert provenance["native_media_retained"] is False
        trace = provenance["tracking_trace"]
        assert trace["schema"] == "openflight-live-tracking-trace-v1"
        assert not trace["marker_slots_are_physical_ids"] and not trace["sensor_exposure_timing_verified"]
        assert len(trace["frames"]) == provenance["analyzed_frame_count"]
        assert any(frame["ball_observation_px"] is not None for frame in trace["frames"])
        assert "no_camera_mode_calibration_candidate" in evidence["measurement_blockers"]
        assert "no_observed_optical_ball_rim" in evidence["measurement_blockers"]
    assert not list(tmp_path.iterdir())


def test_slow_save_does_not_block_observation_or_relabel_captured_shot():
    first_saving, release_save = Event(), Event()
    shots = []
    markers = [[25, 30], [59, 35], [27, 44], [61, 52]]

    def store(evidence, _provenance):
        if not shots:
            first_saving.set()
            assert release_save.wait(6)
        shots.append(evidence)
        return evidence

    live = _live(store, club_profile={"club": "Iron", "reference_px": markers})
    images = synthetic_two_shot_sequence()["frames"]
    try:
        for index, image in enumerate(images[:19]):
            live.offer(_frame(index, image, content_index=index))
        assert first_saving.wait(2)
        live.queue_club_change(LiveClubChange(
            "driver", "driver-calibration", {"club": "Driver", "reference_px": markers}, None, None,
        ))
        for index, image in enumerate(images[19:], 19):
            live.offer(_frame(index, image, content_index=index))
        # A controlled stalled save must not stall observation or prevent the
        # next departure from being retained under its own club binding.
        _wait_for(lambda: live._last_frame == len(images) - 1)
        assert live.status()["armed_club_id"] == "driver"
        assert live.status()["confirmed_count"] == 0
        assert live.status()["dropped_frames"] == 0
        release_save.set()
        _wait_for(lambda: live.confirmed_count == 2)
        assert [row["departure_bracket_indexes"] for row in shots] == [[9, 10], [36, 37]]
        assert [row["club_id"] for row in shots] == ["iron", "driver"]
        assert len({row["session_id"] for row in shots}) == 1
    finally:
        release_save.set()
        live.stop()
        assert live.finished.wait(2)


def test_live_analysis_reuses_original_localizations_without_rerunning_ball_detector(monkeypatch):
    observed_calls = []
    replay_calls = []
    real_localization = real_shot_tracking._shot_ball

    def observe_luminance(image, threshold, minimum_area):
        observed_calls.append(image)
        return real_localization(image, threshold, minimum_area)

    def replay_luminance(image, threshold, minimum_area):
        replay_calls.append(image)
        return real_localization(image, threshold, minimum_area)

    monkeypatch.setattr(live_shot_recording, "_shot_ball", observe_luminance)
    monkeypatch.setattr(real_shot_tracking, "_shot_ball", replay_luminance)
    saved = []
    live = _live(lambda evidence, _provenance: saved.append(evidence) or evidence)
    images = synthetic_two_shot_sequence()["frames"]
    try:
        for index, image in enumerate(images):
            live._observe(index, _frame(index, image, content_index=index))
            if index == 18:
                _wait_for(lambda: live.confirmed_count == 1)
        _wait_for(lambda: live.confirmed_count == 2)
        assert len(observed_calls) == len(images)
        assert not replay_calls
        assert [row["departure_bracket_indexes"] for row in saved] == [[9, 10], [36, 37]]
    finally:
        live.stop()
        assert live.finished.wait(2)


@pytest.mark.parametrize("capture_diagnostics", (False, True))
def test_slow_analysis_backlog_is_bounded_and_distinct_from_dropped_frames(capture_diagnostics):
    first_saving, release_save = Event(), Event()
    shots, diagnostic_clips = [], []

    def store(evidence, _provenance):
        if not shots:
            first_saving.set()
            assert release_save.wait(6)
        shots.append(evidence)
        return evidence

    def retain_diagnostic(_metadata, rows, event):
        diagnostic_clips.append((rows, event))

    live = _live(store, diagnostics=retain_diagnostic if capture_diagnostics else None)
    strike = [frame.image for frame in _reflection_sequence(0, 12, 218)]
    empty = np.full((120, 160), 12, np.uint8)
    try:
        for index, image in enumerate(strike):
            live._observe(index, _frame(index, image, content_index=index))
        assert first_saving.wait(2)
        ongoing = [empty] * 8 + strike
        for index, image in enumerate(ongoing * 2, len(strike)):
            live._observe(index, _frame(index, image, content_index=index))
        assert live.status()["dropped_frames"] == 0
        assert live.status()["analysis_backlog_rejections"] == 1
        report = live.diagnostics()
        assert report["analysis_backlog_rejections"] == report["candidate_events_total"] == 1
        assert report["recent_candidate_events"][0]["reason"] == "analysis_queue_busy"
        assert live.status()["confirmed_count"] == 0
        live.stop()
        assert not live.finished.is_set()
        release_save.set()
        assert live.finished.wait(2)
        assert live.status()["confirmed_count"] == len(shots) == 2
        if capture_diagnostics:
            [(rows, queued)] = [(rows, event) for rows, event in diagnostic_clips if event["decision"] == "not_analyzed"]
            assert queued["reason"] == "analysis_queue_busy"
            assert queued["analysis_wall_ns_before_diagnostic_write"] is None
            assert queued["tracking_trace"]["frames"][0]["frame_index"] == rows[0][0]
            assert queued["tracking_trace"]["frames"][0]["marker_analysis_performed"] is False
        else:
            assert not diagnostic_clips
    finally:
        release_save.set()
        live.stop()
        assert live.finished.wait(2)


def test_next_club_waits_for_a_fresh_address_and_keeps_captured_ownership():
    saved = []
    points = [[25, 30], [59, 35], [27, 44], [61, 52]]
    live = _live(lambda evidence, _provenance: saved.append(evidence) or evidence,
                 club_profile={"club": "Iron", "reference_px": points})
    sequence = synthetic_two_shot_sequence()["frames"]
    try:
        for index, image in enumerate(sequence[:8]):
            live.offer(_frame(index, image, content_index=index))
        _wait_for(lambda: live.status()["state"] == "locked")
        active_run = live.status()["run_id"]
        live.queue_club_change(LiveClubChange(
            "wedge", None, {"club": "Wedge", "reference_px": points}, None, None,
        ))
        live.queue_club_change(LiveClubChange(
            "driver", "driver-calibration", {"club": "Driver", "reference_px": points}, None, None,
        ))
        assert live.status()["armed_club_id"] == "iron"
        assert live.status()["queued_club_id"] == "driver"
        for index, image in enumerate(sequence[8:], 8):
            live.offer(_frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count == 2)
        assert [row["departure_bracket_indexes"] for row in saved] == [[9, 10], [36, 37]]
        assert [row["club_id"] for row in saved] == ["iron", "driver"]
        assert [row["club_label"] for row in saved] == ["Iron", "Driver"]
        assert [row["calibration_id"] for row in saved] == [None, "driver-calibration"]
        assert {row["session_id"] for row in saved} == {"session"}
        assert {row["player_id"] for row in saved} == {"player"}
        assert live.status()["run_id"] == active_run
        assert live.status()["armed_club_id"] == "driver"
        assert live.status()["queued_club_id"] is None
        assert live.status()["dropped_frames"] == 0
    finally:
        live.stop()
        assert live.finished.wait(2)


def test_missing_metric_binding_has_distinct_live_reasons():
    from openflight.camera.live_shot_recording import _metric_blockers

    missing, reason = _metric_blockers(None, None, [8, 9])
    assert missing[0] == "insufficient_image_plane_tracking"
    assert "No camera-matched calibration candidate" in reason
    unmeasured, reason = _metric_blockers({"calibration": {"has_measured_geometry": False}}, {}, [8, 9])
    assert unmeasured[0] == "no_measured_club_geometry"
    assert "does not contain measured club geometry" in reason
    unbound, reason = _metric_blockers({"calibration": {"has_measured_geometry": True}}, {}, [8, 9])
    assert unbound[0] == "unbound_physical_marker_geometry"
    assert "not a verified live marker-to-face binding" in reason
    assert "no_observed_optical_ball_rim" in unbound
    assert "no_supported_contact_phase_model" in unbound
    assert _metric_blockers(None, None, [8, 10])[0] == ["non_adjacent_departure_frames"]


@pytest.mark.parametrize(("centers", "radii", "missing", "expected"), (
    ([(0, 0), (12, 8), (26, 17), (41, 28)], [10, 10, 11, 12], None, True),
    ([(0, 0), (12, 8), (26, 17), (41, 28)], [10, 22, 23, 24], None, False),
    ([(0, 0), (30, 0), (32, 0), (34, 0)], [10, 10, 10, 10], None, False),
    ([(0, 0), (12, 0), (12, 14), (26, 20)], [10, 10, 10, 10], None, False),
    ([(0, 0), (3, 0), (13, 0), (23, 0)], [10, 10, 10, 10], None, False),
    ([(0, 0), (12, 8), (26, 17), (41, 28)], [10, 10, 11, 12], 13, False),
))
def test_gapped_departure_requires_three_distinct_direct_ball_sightings(centers, radii, missing, expected):
    from openflight.camera.live_shot_recording import _continued_gapped_ball_motion

    frames = [
        {"index": index, "ball": {"x": x, "y": y, "radius": radius}, "duplicate": index == missing,
         "ball_source": "configured"}
        for index, (x, y), radius in zip((10, 12, 13, 14), centers, radii, strict=True)
    ]
    report = {"frames": frames}
    shot = {"ball_lock_radius_px": 10}
    assert _continued_gapped_ball_motion(report, shot, [10, 12]) is expected
    assert _continued_gapped_ball_motion(report, None, [10, 11]) is True
    assert _continued_gapped_ball_motion(report, None, [10, 12]) is False


def test_failed_write_never_appears_committed():
    def fail(_evidence, _provenance):
        raise OSError("database unavailable")

    live = _live(fail)
    for index, image in enumerate(synthetic_two_shot_sequence()["frames"][:20]):
        live.offer(_frame(index, image, content_index=index))
    assert live.finished.wait(2)
    status = live.status()
    assert status["state"] == "error"
    assert status["error"] == "database unavailable"
    assert status["latest_shot"] is None
    assert status["confirmed_count"] == 0


@pytest.mark.parametrize("gap", ["duplicate", "delivery_gap"])
def test_insufficient_evidence_does_not_save_shot(tmp_path, gap):
    live = _live()
    images = synthetic_two_shot_sequence()["frames"]
    try:
        for index in range(17):
            source = images[3] if gap == "duplicate" and index < 10 else images[index]
            delivered = index + (gap == "delivery_gap" and index >= 11)
            live.offer(_frame(delivered, source, content_index=index if gap == "delivery_gap" else None))
        _wait_for(lambda: live._last_frame == 16)
        assert live.status()["confirmed_count"] == 0
        assert list(tmp_path.iterdir()) == []
    finally:
        live.stop()
        assert live.finished.wait(2)


def test_static_dark_camera_has_no_false_departure(tmp_path):
    live = _live()
    image = np.zeros((120, 160), np.uint8)
    try:
        for index in range(20):
            live.offer(_frame(index, image))
        _wait_for(lambda: live.status()["identical_luma_run"] == 20)
        assert live.status()["state"] == "seeking"
        assert live.status()["confirmed_count"] == 0
        # A delivery gap and a newly observed raster each start a new run.
        live.offer(_frame(21, image))
        _wait_for(lambda: live.status()["identical_luma_run"] == 1)
        for index in range(22, 25):
            live.offer(_frame(index, image))
        _wait_for(lambda: live.status()["identical_luma_run"] == 4)
        live.offer(_frame(25, np.full_like(image, 1)))
        _wait_for(lambda: live.status()["identical_luma_run"] == 1)
        assert live.status()["confirmed_count"] == 0
    finally:
        live.stop()
        assert live.finished.wait(2)


def test_live_routes_share_existing_camera_owner(tmp_path, monkeypatch):
    from openflight import server
    from openflight.camera import continuous_recording_routes as routes

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    monkeypatch.setattr(routes, "_job", None)
    monkeypatch.setattr(routes, "_live", None)
    monkeypatch.setattr(routes, "_producer_sha", lambda: "a" * 40)
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", tmp_path / "session.sqlite3")
    client = server.app.test_client()

    def post(action, data=None):
        return client.post("/api/face-impact/camera-setup/" + action, json=data or {},
                           headers={"X-OpenFlight-Camera-Setup": "1"})

    assert post("start", {"identity": "fixture:camera-setup-v1", "width": 320, "height": 200, "fps": 60}).status_code == 200
    try:
        _wait_for(lambda: server.windows_usb_runtime.delivered_size is not None)
        response = post("continuous-live-start", {"threshold": 140, "minimum_area": 80})
        assert response.status_code == 200
        assert response.json["live"]["state"] == "seeking"
        assert post("continuous-start", {"seconds": 1}).status_code == 422
        assert post("continuous-live-status").json["live"]["confirmed_count"] == 0
        status = response.json["live"]
        camera = server.windows_usb_runtime
        profile = {
            "club": "Next wedge", "camera_identity": camera.identity_diagnostics["opened"],
            "mode": {"width": 320, "height": 200, "pixel_format": "GRAY8"},
            "reference_px": [[50, 50], [85, 55], [47, 80], [91, 83]],
        }
        queued = {"run_id": status["run_id"], "club_id": "wedge", "club_profile": profile}
        assert post("continuous-live-next-club", {**queued, "run_id": "old-run"}).status_code == 409
        assert post("continuous-live-next-club", {**queued, "player_id": "other"}).status_code == 409
        wrong_camera = {**profile, "camera_identity": "another-camera"}
        assert post("continuous-live-next-club", {**queued, "club_profile": wrong_camera}).status_code == 422
        assert post("continuous-live-next-club", queued).status_code == 200
        _wait_for(lambda: post("continuous-live-status").json["live"]["armed_club_id"] == "wedge")
        assert camera.continuous_recording is routes._live
        assert post("continuous-live-stop").json["live"]["state"] == "stopped"
        assert post("continuous-live-next-club", queued).status_code == 409
        assert routes._live.finished.wait(2)
        assert post("continuous-start", {"seconds": 1}).status_code == 200
        assert post("continuous-live-start", {"threshold": 140, "minimum_area": 80}).status_code == 422
        assert post("continuous-stop").status_code == 200
        assert routes._job.finished.wait(2)
    finally:
        assert post("stop").status_code == 200


def test_one_empty_observation_followed_by_repeated_payloads_does_not_prevent_rearming():
    live = _live()
    sequence = synthetic_two_shot_sequence()["frames"]
    try:
        # Distinct setup + flight, then a camera that supplies the same empty
        # payload repeatedly until a new ball is placed at the original address.
        initial = [_frame(index, image, content_index=index) for index, image in enumerate(sequence[:19])]
        for frame in initial:
            live.offer(frame)
        _wait_for(lambda: live.confirmed_count == 1)
        empty = np.full((120, 160), 12, np.uint8)
        for index in range(19, 28):
            live.offer(_frame(index, empty))
        for index, image in enumerate(sequence[:19], 28):
            live.offer(_frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count == 2)
        assert live.status()["latest_shot"]["departure_bracket_indexes"] == [37, 38]
    finally:
        live.stop()
        assert live.finished.wait(2)


def test_camera_fixture_trigger_commits_to_existing_archive_without_raw_storage(tmp_path, monkeypatch):
    from threading import Event

    from openflight import server
    from openflight.camera import (
        camera_setup_routes as setup,
        continuous_recording_routes as routes,
    )
    from openflight.camera.offline_session_archive import OfflineSessionArchive

    play = Event()
    scene = iter(synthetic_two_shot_sequence()["frames"][:25])
    archive_path = tmp_path / "session.sqlite3"

    class ShotFixture(setup.DiagnosticFixture):
        def read(self):
            sleep(1 / 60)
            if not play.is_set():
                return True, self.image
            frame = np.full((200, 320), 12, np.uint8)
            frame[:120, :160] = next(scene, self.image[:120, :160])
            frame[0, 0] = self.controls.get("fixture_index", 0)
            self.controls["fixture_index"] = (int(frame[0, 0]) + 1) % 70
            return True, frame

    monkeypatch.setattr(server, "mock_mode", True)
    monkeypatch.setattr(server, "windows_usb_runtime", None)
    monkeypatch.setattr(setup, "DiagnosticFixture", ShotFixture)
    monkeypatch.setattr(routes, "_job", None)
    monkeypatch.setattr(routes, "_live", None)
    monkeypatch.setattr(routes, "_producer_sha", lambda: "a" * 40)
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", archive_path)
    client = server.app.test_client()

    def post(action, data=None):
        response = client.post("/api/face-impact/camera-setup/" + action, json=data or {},
                               headers={"X-OpenFlight-Camera-Setup": "1"})
        assert response.status_code == 200, response.get_data(as_text=True)
        return response

    post("start", {"identity": "fixture:camera-setup-v1", "width": 320, "height": 200, "fps": 60})
    try:
        _wait_for(lambda: server.windows_usb_runtime.delivered_size is not None)
        post("continuous-live-start", {"threshold": 140, "minimum_area": 80, "player_id": "p", "club_id": "iron",
                                       "club_label": "Seven iron before calibration"})
        play.set()
        archive = OfflineSessionArchive(archive_path)
        _wait_for(lambda: post("continuous-live-status").json["live"]["confirmed_count"] == 1)
        latest = post("continuous-live-status").json["live"]["latest_shot"]
        assert latest["measurement_status"] == "withheld"
        assert latest["club_id"] == "iron"
        assert latest["club_label"] == "Seven iron before calibration"
        assert latest["detection_settings"] == post("continuous-live-status").json["live"]["detection_settings"] == {
            "threshold": 140, "minimum_area": 80, "marker_threshold": 200,
        }
        assert latest["x_mm"] is latest["y_mm"] is None
        assert all(
            row["optical_review"]["status"] in {"withheld", "candidate_requires_review"}
            for row in latest["contact_evidence"]["endpoints"]
        )
        archive_row = archive.recent_shots(kind="real_live")[0]
        assert latest == {**archive_row["evidence"], "recording_source": archive_row["provenance"]["source"]}
        assert latest["recording_source"] == "synthetic_camera_setup_fixture"
        assert archive.list_sessions() == []
        assert not archive_path.with_suffix(".recordings").exists()
        post("continuous-live-stop")
        assert routes._live.finished.wait(2)
    finally:
        post("stop")



def test_reported_club_is_the_registration_snapshot_not_a_changed_selection():
    club = {
        "club": "Captured driver",
        "reference_px": [[10, 10], [50, 12], [35, 18], [9, 36]],
    }
    live = _live(club_profile=club)
    try:
        assert live.status()["armed_club_label"] == "Captured driver"
        club["club"] = "Not the recorded club"
        for index, image in enumerate(synthetic_two_shot_sequence()["frames"][:20]):
            live.offer(_frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count == 1)
        assert live.status()["latest_shot"]["club_label"] == "Captured driver"
        assert live.status()["armed_club_label"] == "Captured driver"
    finally:
        live.stop()
        assert live.finished.wait(2)


def _reflection_sequence(gap, radius, level, *, add_markers=False):
    import cv2 as cv

    after = 6 + gap
    for index in range(after + 6):
        image = np.full((120, 160), 12, np.uint8)
        center_x = 55 if index < 6 else (None if index < after else 73 + 12 * (index - after))
        if center_x is not None:
            cv.circle(image, (center_x, 72), radius, level, -1)  # pylint: disable=no-member
        if add_markers:
            for center in ((25, 30), (59, 35), (27, 44), (61, 52)):
                cv.circle(image, center, 2, 245, -1)  # pylint: disable=no-member
        yield _frame(index, image, content_index=index)


@pytest.mark.parametrize(("appearance", "saved"), (
    ("immediate-stationary", False),
    ("outgoing-then-return", True),
    ("single-frame", True),
    ("identical-repeats", True),
    ("weak-return", True),
))
def test_adjacent_departure_needs_no_contradictory_fresh_address_ball(appearance, saved):
    import cv2 as cv

    committed = []
    live = _live(lambda evidence, _provenance: committed.append(evidence) or evidence)
    live._ball_options["ball_threshold"] = 200
    live._tracker.ball_threshold = 200
    original = list(_reflection_sequence(0, 12, 218))
    try:
        for index, frame in enumerate(original):
            starts = 9 if appearance == "outgoing-then-return" else 8
            ends = 8 if appearance == "single-frame" else 11
            if starts <= index <= ends:
                scene = np.full((120, 160), 12, np.uint8)
                level = 132 if appearance == "weak-return" else 218
                cv.circle(scene, (55, 72), 12, level, -1)  # pylint: disable=no-member
                frame = _frame(index, scene, content_index=8 if appearance == "identical-repeats" else index)
            live._observe(index, frame)
        _wait_for(lambda: live.confirmed_count + live.unconfirmed_motion_count == 1)
        assert bool(committed) is saved
        if saved:
            assert committed[0]["departure_bracket_indexes"] == [5, 6]
        else:
            report = live.diagnostics()
            assert report["unconfirmed_motion_count"] == 1
            assert report["recent_candidate_events"][0]["reason"] == "ball_reappeared_at_address"
    finally:
        live.stop()
        assert live.finished.wait(2)


@pytest.mark.parametrize(("gap", "radius", "level", "markers", "saved"), (
    (2, 8, 132, False, False), (0, 8, 132, False, True),
    (2, 12, 132, False, True), (2, 8, 218, False, True), (2, 8, 132, True, True),
))
def test_tiny_dim_gapped_events_need_other_evidence_to_save(gap, radius, level, markers, saved):
    # A small stationary-looking highlight can be followed by two moving
    # reflections without a distinctly observed transition.
    committed = []
    club = {"club": "fixture", "reference_px": [[25, 30], [59, 35], [27, 44], [61, 52]]}
    live = _live(lambda evidence, _provenance: committed.append(evidence) or evidence,
                 club_profile=club if markers else None)
    live._ball_options.update(ball_threshold=220, ball_minimum_area=120)
    live._tracker.ball_threshold = 220
    live._tracker.ball_minimum_area = 120
    try:
        # Keep the actual observer/replay logic but use deterministic frame delivery.
        for index, frame in enumerate(_reflection_sequence(gap, radius, level, add_markers=markers)):
            live._observe(index, frame)
        _wait_for(lambda: live.confirmed_count + live.unconfirmed_ir_count == 1)
        status = live.status()
        assert bool(committed) is saved
        assert status["confirmed_count"] == int(saved)
        assert status["unconfirmed_ir_count"] == int(not saved)
        if saved:
            assert committed[0]["departure_bracket_indexes"] == [5, 6 + gap]
            assert not committed[0]["physically_validated"]
        else:
            assert status["latest_shot"] is None
            diagnostic = live.diagnostics()
            assert diagnostic["native_media_included"] is diagnostic["sensor_timing_verified"] is False
            assert "player_id" not in diagnostic and "latest_shot" not in diagnostic
            assert diagnostic["recent_candidate_events"] == [{
                "reason": "unconfirmed_faint_event",
                "departure_bracket_indexes": [5, 6 + gap],
                "decision_frame_index": 12,
            }]
    finally:
        live.stop()
        assert live.finished.wait(2)


def test_unconfirmed_faint_event_does_not_prevent_a_later_automatic_registration():
    live = _live()
    live._ball_options.update(ball_threshold=220, ball_minimum_area=120)
    live._tracker.ball_threshold = 220
    live._tracker.ball_minimum_area = 120
    first = [frame.image for frame in _reflection_sequence(2, 8, 132)]
    reset = [np.full((120, 160), 12, np.uint8) for _ in range(10)]
    second = [frame.image for frame in _reflection_sequence(0, 8, 218)]
    try:
        for index, image in enumerate(first):
            live._observe(index, _frame(index, image, content_index=index))
        # Verify rearming after an actual rejection, not the unrelated
        # policy of dropping arrivals while the one-item analysis queue is full.
        _wait_for(lambda: live.unconfirmed_ir_count == 1)
        for index, image in enumerate([*reset, *second], len(first)):
            live._observe(index, _frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count == 1)
        status = live.status()
        assert status["analysis_backlog_rejections"] == 0
        assert status["unconfirmed_ir_count"] == 1
        assert status["confirmed_count"] == 1
        assert status["latest_shot"]["departure_bracket_indexes"] == [29, 30]
    finally:
        live.stop()
        assert live.finished.wait(2)


def test_default_capture_keeps_twenty_original_frames_on_each_side_of_confirmation():
    captured = []
    live = _live(lambda evidence, provenance: captured.append(provenance) or evidence, window=None)
    scene = synthetic_two_shot_sequence()["frames"]
    # Arm well before the first swing, then leave enough frames for the complete tail.
    images = [np.zeros_like(scene[0])] * 20 + list(scene[:25]) + [np.zeros_like(scene[0])] * 12
    try:
        for index, image in enumerate(images):
            live.offer(_frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count == 1)
        assert live.status()["capture_window"] == {"pre_frames": 20, "post_frames": 20}
    finally:
        live.stop()
        assert live.finished.wait(2)
    [provenance] = captured
    window = provenance["analysis_window"]
    assert window["actual_pre_frames"] == window["actual_post_frames"] == 20
    assert window["confirmation_frame_index"] - window["first_frame_index"] == 20
    assert window["last_frame_index"] - window["confirmation_frame_index"] == 20
    assert provenance["analyzed_frame_count"] == 41
    assert not provenance["native_media_retained"]


@pytest.mark.parametrize("window", [
    (True, 20), (20, 2), (6, 20), (121, 3), (10.5, 3), (20, 121),
])
def test_invalid_advanced_capture_window_is_rejected(window):
    with pytest.raises(ValueError, match="before and"):
        _live(window=window)


def test_large_mode_uses_a_bounded_default_and_rejects_an_explicit_oversized_window():
    from openflight.camera.live_shot_recording import _capture_window

    assert _capture_window(None, 11) == (7, 3)
    assert _capture_window(None, 32) == (16, 15)
    with pytest.raises(ValueError, match="camera mode's memory budget"):
        _capture_window({"pre_frames": 20, "post_frames": 20}, 32)
    with pytest.raises(ValueError, match="requires pre_frames and post_frames"):
        _capture_window({"pre_frames": 8}, 48)


@pytest.mark.parametrize("label_only", [False, True])
def test_twenty_frame_tail_keeps_first_shot_club_when_next_address_changes_early(label_only):
    rows = []
    markers = [[60, 45], [100, 45], [56, 75], [104, 75]]
    live = _live(lambda evidence, provenance: rows.append((evidence, provenance)) or evidence,
                 window=None, club_profile={"club": "Iron", "reference_px": markers})
    scene = synthetic_two_shot_sequence()["frames"]
    try:
        # Keep the new club queued while the first ball is locked and its shot is pending.
        for index, image in enumerate(scene[:10]):
            live._observe(index, _frame(index, image, content_index=index))
        live._offered = 10
        live.queue_club_change(LiveClubChange(
            "wedge", None, None if label_only else {"club": "Wedge", "reference_px": markers}, None, None, "Wedge",
        ))
        for index, image in enumerate([*scene[10:], *[np.zeros_like(scene[0])] * 20], 10):
            live._observe(index, _frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count == 2)
    finally:
        live.stop()
        assert live.finished.wait(2)
    assert [row["club_id"] for row, _ in rows] == ["iron", "wedge"]
    assert [row["club_label"] for row, _ in rows] == ["Iron", "Wedge"]
    assert [row["departure_bracket_indexes"] for row, _ in rows] == [[9, 10], [36, 37]]
    assert [p["analysis_window"]["actual_post_frames"] for _, p in rows] == [20, 20]


def test_live_input_diagnostics_distinguish_upstream_sequence_gaps_from_skips(monkeypatch):
    entered, release = Event(), Event()
    observations = []
    observe = LiveShotRecording._observe

    def hold_first(live, index, frame):
        observations.append(index)
        if index == 0:
            entered.set()
            assert release.wait(4)
        return observe(live, index, frame)

    monkeypatch.setattr(LiveShotRecording, "_observe", hold_first)
    live = _live()
    image = np.zeros((120, 160), np.uint8)

    def offer_with(index, metadata):
        frame = _frame(index, image)
        frame.driver_sample.update(metadata)
        live.offer(frame)

    try:
        live.offer(_frame(0, image))
        assert entered.wait(1)
        for index in range(1, 68):
            # One forward gap, a marked epoch change, unknown metadata and nonforward input.
            sample = {"delivery_sequence": index + 2}
            if index == 3:
                sample["delivery_sequence"] = 20
                sample["discontinuity"] = True
            elif index == 4:
                sample["delivery_sequence"] = None
            elif index == 6:
                sample["delivery_sequence"] = 7
            offer_with(index, sample)
        release.set()
        _wait_for(lambda: live.status()["input_diagnostics"]["observed_frames"] == 65)
        live.offer(_frame(69, image))
        _wait_for(lambda: live.status()["input_diagnostics"]["observed_frames"] == 66)
    finally:
        release.set()
        live.stop()
        assert live.finished.wait(2)
    diagnostics = live.status()["input_diagnostics"]
    assert diagnostics["offered_frames"] == 69
    assert diagnostics["queue_skipped_frames"] == 3
    assert diagnostics["driver_discontinuities"] == 1
    assert diagnostics["nonforward_sequences"] == 1
    assert diagnostics["unseen_delivery_numbers"] == 2  # one before plus one after the queue skip
    assert diagnostics["repeated_luma_frames"] > 0
    assert observations == [*range(65), 68]

@pytest.mark.parametrize("fail", [False, True])
def test_opted_in_replay_write_does_not_change_measurement_or_hide_storage_failure(fail):
    rows, captured = [], []

    def store(evidence, provenance):
        rows.append((evidence, provenance))
        return evidence

    def retain(metadata, observations, event):
        assert metadata["source"] == "synthetic_camera_setup_fixture"
        assert event["measurement_status"] == "withheld"
        assert event["departure_bracket_indexes"] == [9, 10]
        captured.extend(observations)
        if fail:
            raise OSError("Insufficient free space")
        return "a" * 32

    live = _live(store, retain=retain)
    try:
        for index, image in enumerate(synthetic_two_shot_sequence()["frames"][:20]):
            live.offer(_frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count == 1)
        assert live.status()["retain_original_clips"]
    finally:
        live.stop()
        assert live.finished.wait(2)
    [(evidence, provenance)] = rows
    assert len(captured) == provenance["analyzed_frame_count"]
    assert evidence["measurement_status"] == "withheld" and evidence["x_mm"] is None
    if fail:
        assert evidence["replay_retention_error"] == "Insufficient free space"
        assert "replay_recording_id" not in evidence and not provenance["native_media_retained"]
    else:
        assert evidence["replay_recording_id"] == "a" * 32 and provenance["native_media_retained"]


def test_club_training_label_cannot_supply_calibration_without_matching_geometry():
    from openflight.camera.continuous_recording_routes import _live_club_label

    identity = {"club_id": "wedge", "calibration_id": None}
    assert _live_club_label({"club_label": " Wedge "}, None, identity) == "Wedge"
    with pytest.raises(ValueError, match="identity"):
        _live_club_label({"club_label": "Wedge"}, None, {**identity, "club_id": None})
    with pytest.raises(ValueError, match="cannot supply a calibration"):
        _live_club_label({"club_label": "Wedge"}, None, {**identity, "calibration_id": "not-bound"})
    assert _live_club_label({"club_label": "Different"}, {"club": "Verified Wedge"}, identity) == "Verified Wedge"


@pytest.mark.parametrize(("occluder", "after"), (("shoe", 9), ("leg", 10)))
def test_live_does_not_save_ball_sized_reflection_on_large_occluder(occluder, after):
    """Two genuinely moving highlights are not enough when they ride an occlusion."""
    import cv2 as cv

    committed = []
    live = _live(lambda evidence, _provenance: committed.append(evidence) or evidence, window=(15, 12))
    live._ball_options.update(ball_threshold=180, ball_minimum_area=120)
    live._tracker.ball_threshold = 180
    live._tracker.ball_minimum_area = 120
    try:
        for index in range(50):
            image = np.full((120, 160), 32, np.uint8)
            if index < 9:
                cv.circle(image, (67, 60), 10, 235, -1)  # pylint: disable=no-member
            elif index < 30:
                center = (min(136, 67 + (index - 8) * (6 if occluder == "shoe" else 5)), 60)
                x, y = center
                if occluder == "shoe":
                    cv.ellipse(image, (x - 22, y + 8), (35, 22), 30, 0, 360, 104, -1)  # pylint: disable=no-member
                else:
                    cv.rectangle(image, (x - 25, 3), (x + 4, 112), 111, -1)  # pylint: disable=no-member
                cv.circle(image, center, 10, 235, -1)  # pylint: disable=no-member
            live._observe(index, _frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count + live.unconfirmed_motion_count == 1)
        assert not committed
        assert live.diagnostics()["recent_candidate_events"] == [{
            "reason": "unconfirmed_ball_occlusion",
            "departure_bracket_indexes": [8, after],
            "decision_frame_index": after + 13,
        }]
    finally:
        live.stop()
        assert live.finished.wait(2)


def test_delayed_confirmation_retains_last_distinct_stationary_original():
    """Duplicate deliveries must not evict already observed departure evidence."""
    import cv2 as cv

    saved = []
    live = _live(lambda evidence, provenance: saved.append((evidence, provenance)) or evidence, window=(7, 3))
    try:
        for index in range(25):
            image = np.full((120, 160), 12, np.uint8)
            x = 55 if index < 17 else 65 + 8 * (index - 17)
            cv.circle(image, (x, 65), 12, 218, -1)  # pylint: disable=no-member
            live._observe(index, _frame(index, image, content_index=index if index < 7 or index >= 17 else 6))
        _wait_for(lambda: live.confirmed_count == 1 or live.diagnostics()["candidate_events_total"] > 0)
        assert live.confirmed_count == 1, live.diagnostics()["recent_candidate_events"]
        [(evidence, provenance)] = saved
        assert evidence["departure_bracket_indexes"] == [6, 17]
        assert provenance["analysis_window"]["first_frame_index"] == 2
        assert provenance["analysis_window"]["actual_pre_frames"] == 16
        assert provenance["analysis_window"]["configured_pre_frames"] == 7
        assert provenance["analysis_window"]["actual_post_frames"] == 3
        assert evidence["measurement_status"] == "withheld"
    finally:
        live.stop()
        assert live.finished.wait(2)


@pytest.mark.parametrize(("appearance", "retain_enabled", "expected"), (
    ("shot", False, None),
    ("shot", True, "accepted"),
    ("shoe", True, "rejected"),
))
def test_opt_in_candidate_clips_preserve_real_flow_without_changing_training(appearance, retain_enabled, expected):
    import cv2 as cv

    saved, clips = [], []
    live = _live(lambda evidence, _provenance: saved.append(evidence) or evidence,
                 diagnostics=(lambda _metadata, rows, event: clips.append((rows, event))) if retain_enabled else None,
                 window=(15, 12))
    images = list(synthetic_two_shot_sequence()["frames"][:26])
    if appearance == "shoe":
        images = []
        for index in range(35):
            scene = np.full((120, 160), 32, np.uint8)
            x = 67 if index < 9 else min(136, 67 + (index - 8) * 6)
            if index >= 9:
                cv.ellipse(scene, (x - 22, 68), (35, 22), 30, 0, 360, 104, -1)  # pylint: disable=no-member
            cv.circle(scene, (x, 60), 10, 235, -1)  # pylint: disable=no-member
            images.append(scene)
    try:
        for index, image in enumerate(images):
            live._observe(index, _frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count + live.unconfirmed_motion_count == 1)
    finally:
        live.stop()
        assert live.finished.wait(2)
    assert len(saved) == (appearance == "shot")
    assert len(clips) == (expected is not None)
    if expected is not None:
        [(rows, event)] = clips
        assert event["decision"] == expected
        assert event["live_shot_id"] == (saved[0]["shot_id"] if saved else None)
        assert not event["physically_validated"] and not event["sensor_exposure_timing_verified"]
        assert event["analysis_wall_ns_before_diagnostic_write"] > 0
        assert [row["frame_index"] for row in event["tracking_trace"]["frames"]] == [row[0] for row in rows]
        assert any(row["ball_observation_px"] for row in event["tracking_trace"]["frames"])
        assert event["reason"] == ("unconfirmed_ball_occlusion" if appearance == "shoe" else "departure_confirmed")


def test_moving_specular_highlight_cannot_leave_the_original_ball_at_address():
    """A brighter false candidate can hide a still-present IR ball from global detection."""
    import cv2 as cv

    saved = []
    live = _live(lambda evidence, _provenance: saved.append(evidence) or evidence, window=(15, 12))
    live._ball_options.update(ball_threshold=220, ball_minimum_area=200)
    live._tracker.ball_threshold = 220
    live._tracker.ball_minimum_area = 200
    try:
        for index in range(34):
            image = np.full((120, 160), 12, np.uint8)
            cv.circle(image, (38, 64), 10, 192, -1)  # pylint: disable=no-member
            if 10 <= index <= 14:
                cv.circle(image, (70 + 12 * (index - 10), 64), 10, 240, -1)  # pylint: disable=no-member
            live._observe(index, _frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count + live.unconfirmed_motion_count == 1)
        assert not saved
        [event] = live.diagnostics()["recent_candidate_events"]
        assert event["reason"] == "ball_still_visible_at_address"
        assert event["departure_bracket_indexes"] == [9, 10]
    finally:
        live.stop()
        assert live.finished.wait(2)


@pytest.mark.parametrize("event", ("placement", "removal", "practice_swing", "occlusion", "light_shift"))
def test_idle_golf_activity_does_not_save_a_shot(event):
    """Ordinary address activity without outgoing ball motion must not save a result."""
    import cv2 as cv

    saved = []
    live = _live(lambda evidence, _provenance: saved.append(evidence) or evidence)
    try:
        for index in range(35):
            image = np.full((120, 160), 12, np.uint8)
            hidden = (
                (event == "placement" and index < 8)
                or (event == "removal" and index >= 10)
                or (event == "occlusion" and 10 <= index <= 12)
            )
            if not hidden:
                cv.circle(image, (64, 64), 11, 234, -1)  # pylint: disable=no-member
            if event == "practice_swing" and 6 <= index < 16:
                for x, y in ((4, 17), (8, 24), (15, 20), (13, 30)):
                    cv.circle(image, (x + 7 * index, y), 2, 255, -1)  # pylint: disable=no-member
            if event == "light_shift" and 8 <= index < 12:
                image[:] = np.minimum(image.astype(np.int16) + 99, 255)
            live._observe(index, _frame(index, image, content_index=index))
        live.stop()
        assert live.finished.wait(2)
        assert not saved
    finally:
        live.stop()
        assert live.finished.wait(2)


def test_unreproduced_live_candidate_remains_a_diagnostic_instead_of_a_shot():
    """A rolling lock can outlive the independent address originals in its clip."""
    saved, retained = [], []

    def store(evidence, _provenance):
        saved.append(evidence)
        return evidence

    def diagnostic(_metadata, _rows, event):
        retained.append(event)
        return "a" * 32

    live = _live(store, diagnostics=diagnostic)
    scene = synthetic_two_shot_sequence()["frames"]
    try:
        # The lightweight observer sees enough distinct images to lock initially.
        for index in range(3):
            live._observe(index, _frame(index, scene[9], content_index=index))
        # A long run repeats the last visible address pixels. The retained tail
        # can contain only one independent address original, then outgoing images.
        for index in range(3, 15):
            live._observe(index, _frame(index, scene[9], content_index=2))
        live._observe(15, _frame(15, scene[9], content_index=15))
        for index, image in enumerate(scene[10:15], 16):
            live._observe(index, _frame(index, image, content_index=index))
        _wait_for(lambda: bool(saved or retained))
        assert not saved
        assert live.confirmed_count == 0
        assert live.diagnostics()["recent_candidate_events"][-1] == {
            "reason": "unconfirmed_replay_departure",
            "departure_bracket_indexes": [15, 16],
            "decision_frame_index": 20,
        }
    finally:
        live.stop()
        assert live.finished.wait(2)


@pytest.mark.parametrize(("large_outgoing", "return_count", "expected"), (
    (True, 2, True), (True, 1, False), (False, 2, False),
))
def test_larger_bright_candidate_cannot_supersede_a_returning_dim_address(
    large_outgoing, return_count, expected,
):
    from openflight.camera.live_shot_recording import _alternate_ball_remains_at_address
    radius = 27.0 if large_outgoing else 10.0
    tracks = [(12, 45, 80, 10.0, "dim_ir"), (13, 105, 78, radius, "configured"),
              (14, 110, 78, radius, "configured"), (15, 44, 80, 10.6, "dim_ir")]
    if return_count == 2:
        tracks.append((17, 45, 81, 10.4, "dim_ir"))
    report = {"frames": [
        {"index": i, "duplicate": False, "ball_source": source,
         "ball": {"x": x, "y": y, "radius": size}} for i, x, y, size, source in tracks
    ]}
    shot = {"ball_lock_px": [45, 80], "ball_lock_radius_px": 10., "departure_confirmed_index": 14}
    assert _alternate_ball_remains_at_address(report, shot, [12, 13]) is expected


def test_live_status_names_apparent_ball_size_change_until_a_fresh_stable_lock():
    import cv2 as cv

    live = _live()

    def observe(index, radius):
        image = np.full((120, 160), 12, dtype=np.uint8)
        if radius is not None:
            cv.circle(image, (50, 72), radius, 180, -1)  # pylint: disable=no-member
        live.offer(_frame(index, image, content_index=index))
        _wait_for(lambda: live.status()["input_diagnostics"]["observed_frames"] == index + 1)

    try:
        for index, radius in enumerate((10, 10, 10)):
            observe(index, radius)
        _wait_for(lambda: live.status()["registration_stage"] == "ready_for_shot")
        observe(3, 21)
        _wait_for(lambda: live.status()["registration_stage"] == "ball_size_unstable")
        assert live.diagnostics()["registration_stage"] == "ball_size_unstable"
        observe(4, None)
        _wait_for(lambda: live.status()["registration_stage"] == "waiting_for_ball")
        for index in (5, 6, 7):
            observe(index, 10)
        _wait_for(lambda: live.status()["registration_stage"] == "ready_for_shot")
        assert live.confirmed_count == 0
    finally:
        live.stop()
        assert live.finished.wait(2)


@pytest.mark.parametrize("unknown_index", (9, 10, 11, 12))
def test_mixed_delivery_receipts_do_not_create_a_shot_across_unknown_frame(unknown_index):
    saved = []
    live = _live(lambda shot, _: saved.append(shot) or shot)
    try:
        # Keep payloads, pixels and local indexes identical. Only one native
        # counter becomes unavailable around departure or pending capture.
        for index, image in enumerate(synthetic_two_shot_sequence()["frames"]):
            frame = _frame(index, image, content_index=index)
            if index == unknown_index:
                frame.driver_sample["delivery_sequence"] = None
            live.offer(frame)
        _wait_for(lambda: live._last_frame == index)
    finally:
        live.stop()
        assert live.finished.wait(2)
    assert [shot["departure_bracket_indexes"] for shot in saved] == [[36, 37]]
    if unknown_index == 12:
        assert live.status()["input_diagnostics"]["interrupted_windows"] == 1


def test_fully_unnumbered_legacy_shot_registration_is_unchanged():
    saved = []
    live = _live(lambda shot, _: saved.append(shot) or shot)
    try:
        for index, image in enumerate(synthetic_two_shot_sequence()["frames"]):
            frame = _frame(index, image, content_index=index)
            frame.driver_sample.pop("delivery_sequence")
            live.offer(frame)
        _wait_for(lambda: live._last_frame == index)
    finally:
        live.stop()
        assert live.finished.wait(2)
    assert [shot["departure_bracket_indexes"] for shot in saved] == [[9, 10], [36, 37]]


def test_sustained_unknown_receipts_do_not_become_a_legacy_shot_after_native_start():
    saved = []
    live = _live(lambda shot, _: saved.append(shot) or shot)
    try:
        for index, image in enumerate(synthetic_two_shot_sequence()["frames"]):
            frame = _frame(index, image, content_index=index)
            if 1 <= index < 19:
                frame.driver_sample.pop("delivery_sequence")
            live.offer(frame)
        _wait_for(lambda: live._last_frame == index)
    finally:
        live.stop()
        assert live.finished.wait(2)
    assert [shot["departure_bracket_indexes"] for shot in saved] == [[36, 37]]


def test_loss_status_and_rearm_without_running_the_detector_on_unnumbered_suffix(monkeypatch):
    live = _live()
    seen = []
    original = live_shot_recording._shot_ball

    def detect(image, threshold, minimum_area):
        seen.append(int(image[0, 0]))
        return original(image, threshold, minimum_area)

    monkeypatch.setattr(live_shot_recording, "_shot_ball", detect)
    images = synthetic_two_shot_sequence()["frames"]
    try:
        for index, image in enumerate(images[:16]):
            frame = _frame(index, image, content_index=index)
            if index >= 9:
                frame.driver_sample.pop("delivery_sequence")
            live.offer(frame)
        _wait_for(lambda: live._last_frame == 15)
        assert live.status()["registration_stage"] == "waiting_for_camera_delivery_evidence"
        assert not set(range(9, 16)) & set(seen)
        assert live.status()["input_diagnostics"]["repeated_luma_frames"] == 0
        for index, image in enumerate(images[16:], 16):
            live.offer(_frame(index, image, content_index=index))
        _wait_for(lambda: live.confirmed_count == 1)
        assert live.status()["latest_shot"]["departure_bracket_indexes"] == [36, 37]
        assert live.status()["registration_stage"] != "waiting_for_camera_delivery_evidence"
    finally:
        live.stop()
        assert live.finished.wait(2)
