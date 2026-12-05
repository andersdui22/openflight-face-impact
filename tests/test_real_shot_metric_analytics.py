"""Full-archive calibrated-estimate aggregation (no physical validation claims)."""

import json
from hashlib import sha256

import pytest

from openflight.camera.offline_session_archive import OfflineSessionArchive
from openflight.camera.real_shot_metric_analytics import metric_archive_analytics
from openflight.camera.real_shot_metric_history import save_metric_review
from openflight.camera.real_shot_metric_review import review_metric_impact


def _pair(ordinal):
    return [sha256(f"{ordinal}:{side}".encode()).hexdigest() for side in ("left", "right")]


def _profile(player="player", club="club"):
    return {"playerId": player, "playerName": "Test Player", "clubId": club,
            "clubName": "Test Club", "guest": False}


def _row(ordinal, *, point=(0., 0.), session="first", **changes):
    x, y = point
    return {
        "shot_id": f"shot-{ordinal}", "session_id": session, "profile": _profile(),
        "status": "calibrated_input_estimate", "physically_validated": False,
        "recording_source": "native_camera_diagnostic", "calibration_id": "lens-A",
        "club_model_id": "iron", "geometryRevision": "a" * 64,
        "hypothesis_method": "bound_marker_and_silhouette_interpolation",
        "outline_xy_mm": [[-40, -25], [40, -25], [40, 25], [-40, 25]],
        "departure_bracket_indexes": [0, 1],
        "impact": {"x_mm": x, "y_mm": y, "physically_validated": False,
                   "x_bounds_mm": [x-1, x+1], "y_bounds_mm": [y-1, y+1]},
        **changes,
    }


def _save(archive, row, pair=None):
    if pair is None:
        pair = _pair(row["shot_id"])
    archive.save(row, {"frame_sha256": pair}, kind="real_metric_review")


def test_full_archive_beyond_page_preserves_moments_histogram_and_filters(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    for ordinal in range(203):
        _save(archive, _row(ordinal, point=(3., 6.) if ordinal < 200 else (1., 2.),
                            session="first" if ordinal < 200 else "second"))
    _save(archive, _row("other-player", profile=_profile(player="visitor")))
    archive.save({"shot_id": "not-metric", "session_id": "first"}, {}, kind="real_live")
    report = metric_archive_analytics(archive, {"player_id": "player", "club_id": "club"})
    assert report["physical_statistics"] is None
    assert report["counts"] == {"records": 203, "withheld": 0, "ineligible": 0,
                                "repeat_evidence": 0, "eligible_estimates": 203}
    group, = report["estimate_groups"]
    assert group["physically_validated"] is False
    assert group["count"] == 203
    assert group["mean_xy_mm"] == pytest.approx([603 / 203, 1206 / 203])
    var = 4 * (200 / 203) * (3 / 203)
    assert group["population_covariance_mm2"][0] == pytest.approx([var, 2 * var])
    assert group["population_covariance_mm2"][1] == pytest.approx([2 * var, 4 * var])
    assert group["rms_spread_mm"] == pytest.approx((5 * var) ** .5)
    assert group["axis_population_std_mm"] == pytest.approx([var ** .5, 2 * var ** .5])
    assert group["mean_radial_distance_mm"] == pytest.approx((603 / 203) * 5 ** .5)
    assert group["counts_within_face_origin_mm"] == {"5": 3, "10": 203, "15": 203}
    assert group["spread_ellipse"] is None
    assert sum(map(sum, group["heatmap"]["counts_low_to_high_y"])) == 203
    assert group["plotted_estimates"] == {
        "points_xy_mm_newest_saved_first": [[1., 2.]] * 3 + [[3., 6.]] * 200,
        "limit": 256, "truncated": False,
    }
    assert {sub["session_id"]: sub["count"] for sub in group["sessions"]} == {"first": 200, "second": 3}
    assert {sub["session_id"]: sub["counts_within_face_origin_mm"] for sub in group["sessions"]} == {
        "first": {"5": 0, "10": 200, "15": 200}, "second": {"5": 3, "10": 3, "15": 3},
    }
    assert metric_archive_analytics(archive, {"session_id": "second"})["counts"]["records"] == 3
    assert metric_archive_analytics(archive, {"date_from": "2999-01-01"})["counts"]["records"] == 0
    assert json.dumps(report, allow_nan=False)
    with pytest.raises(ValueError, match="filters"):
        metric_archive_analytics(archive, {"unrecognised": "filter"})


def test_separates_methods_source_and_geometry_and_excludes_invalid_and_repeat_rows(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    accepted = _row(0)
    _save(archive, accepted, _pair(0))
    _save(archive, _row(1, recording_source="synthetic_camera_setup_fixture"))
    _save(archive, _row(2, geometryRevision="b" * 64))
    _save(archive, _row(3, hypothesis_method="independent_3d_hypotheses"))
    _save(archive, _row(4, status="insufficient_contact_evidence", impact=None))
    _save(archive, _row(5, physically_validated=True))
    _save(archive, _row(6, point=(100., 100.)))
    _save(archive, _row(7), ["a" * 64, "a" * 64])
    _save(archive, _row(8), _pair(0))
    report = metric_archive_analytics(archive)
    assert report["counts"] == {"records": 9, "withheld": 1, "ineligible": 3,
                                "repeat_evidence": 1, "eligible_estimates": 4}
    groups = report["estimate_groups"]
    assert len({group["group_id"] for group in groups}) == 4
    assert all(group["population_covariance_mm2"] is None for group in groups)
    assert all(group["rms_spread_mm"] is None for group in groups)


def test_counts_withheld_live_registrations_without_admitting_them_to_the_heatmap(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    _save(archive, _row(1, session="mixed"))
    before = metric_archive_analytics(archive, {"player_id": "player", "session_id": "mixed"})

    def save_live(shot, *, status="withheld", player="player"):
        evidence = {"shot_id": shot, "session_id": "mixed", "player_id": player, "club_id": "club",
                    "measurement_status": status, "physically_validated": False}
        archive.save(evidence, {"source": "synthetic_camera_setup_fixture"}, kind="real_live")

    save_live("no-contact")
    save_live("incomplete", status="calibrated_input_estimate")
    save_live("wrong-player", player="visitor")
    save_live("excluded")
    assert archive.exclude_false_live_registration("mixed", "excluded")
    result = metric_archive_analytics(archive, {"player_id": "player", "session_id": "mixed"})
    assert result["counts"] == {"records": 3, "withheld": 1, "ineligible": 1,
                                "repeat_evidence": 0, "eligible_estimates": 1}
    assert result["estimate_groups"] == before["estimate_groups"]
    assert result["physical_statistics"] is None


def test_reuses_outline_validation_only_for_identical_geometry(tmp_path, monkeypatch):
    from openflight.camera import real_shot_metric_analytics as analytics

    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    for ordinal in range(10):
        _save(archive, _row(ordinal))
    for ordinal in range(10, 20):
        _save(archive, _row(ordinal, outline_xy_mm=[[-40, -25], [0, 0], [40, 25], [-40, 25]]))
    calls = []
    validate = analytics._outline_vertices  # pylint: disable=protected-access

    def counted(vertices):
        calls.append(vertices)
        return validate(vertices)

    monkeypatch.setattr(analytics, "_outline_vertices", counted)
    result = metric_archive_analytics(archive)
    assert len(calls) == 2  # Accepted face and separately rejected geometry, despite their same revision ID.
    assert result["counts"]["eligible_estimates"] == result["counts"]["ineligible"] == 10
    assert len(result["estimate_groups"]) == 1


def test_archived_solver_result_uses_current_production_dto(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    manifest = {"id": "test", "camera_session_id": "session", "source": "synthetic_camera_setup_fixture",
                "mode": {"width": 640, "height": 480}, "frames": [
                    {"index": index, "sha256": digest} for index, digest in enumerate(_pair(1))
                ]}
    document = {
        "schema": "openflight-contact-evidence-v1", "recording_id": manifest["id"],
        "departure_bracket_indexes": [0, 1], "frame_sha256": _pair(1), "calibration_id": "test-lens",
        "pose_evidence": "synthetic pose", "ball_evidence": "synthetic tangent sphere",
        "face": {"family": "iron", "model_id": "model", "surface": "planar",
                 "width_mm": 80, "height_mm": 50, "evidence_source": "synthetic"},
        "outline_xy_mm": [[-40, -25], [40, -25], [40, 25], [-40, 25]],
        "ball_radius_mm": 21.335, "max_spread_mm": 2., "tangency_tolerance_mm": .1,
        "hypotheses": [{"rotation": [[0, 0, 1], [1, 0, 0], [0, 1, 0]],
                        "translation_mm": [10, 40, 300],
                        "ball_center_camera_mm": [31.335, 40+x, 300+y]}
                       for x, y in [(12, -9), (11, -9), (12, -8)]],
    }
    result = review_metric_impact(manifest, document)
    save_metric_review(archive, manifest, document, {**result, "analysis_sha": "abc"}, _profile())
    group, = metric_archive_analytics(archive)["estimate_groups"]
    assert group["mean_xy_mm"] == pytest.approx([12., -9.])
    assert group["recording_source"] == "synthetic_camera_setup_fixture"


def test_caps_reported_groups_and_sessions_without_truncating_aggregation(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    # Newest group is the only one with more than 24 eligible sessions.
    for index in range(25):
        _save(archive, _row(f"group-{index}", profile=_profile(club=f"club-{index}")))
    for index in range(25):
        _save(archive, _row(f"session-{index}", session=f"session-{index}"))
    report = metric_archive_analytics(archive)
    assert report["counts"]["eligible_estimates"] == 50
    assert report["estimate_group_count"] == 26
    assert report["estimate_groups_truncated"]
    assert len(report["estimate_groups"]) == report["report_caps"]["estimate_groups"]
    group = report["estimate_groups"][0]
    assert group["count"] == group["session_count"] == 25
    assert group["sessions_truncated"]
    assert len(group["sessions"]) == report["report_caps"]["sessions_per_group"]


def test_protected_route_is_read_only_and_not_capped_like_history(tmp_path, monkeypatch):
    from openflight import server
    from openflight.camera.continuous_recording_routes import _analytics_lock

    monkeypatch.setattr(server, "mock_mode", True)
    archive_path = tmp_path / "data" / "archive.sqlite3"
    monkeypatch.setitem(server.app.config, "OFFLINE_IMPACT_ARCHIVE_PATH", archive_path)
    monkeypatch.setenv("OPENFLIGHT_PHYSICAL_CAMERA_TOKEN", "test-portable")
    client = server.app.test_client()
    route = "/api/face-impact/camera-setup/continuous-metric-analytics"
    local = {"X-OpenFlight-Camera-Setup": "1"}
    desktop = {**local, "X-OpenFlight-Physical-Camera": "test-portable"}

    assert client.post(route, json={}, headers=local).status_code == 403
    assert client.post(route, json={}, headers={**desktop, "Origin": "https://unexpected.example"}).status_code == 403
    assert client.post(route, json={}, headers=desktop, environ_overrides={"REMOTE_ADDR": "203.0.113.1"}).status_code == 403
    assert not archive_path.parent.exists()
    empty = client.post(route, json={}, headers=desktop)
    assert empty.status_code == 200
    assert empty.json["estimate_groups"] == []
    assert not archive_path.parent.exists()
    assert client.post(route, json={"offset": 3}, headers=desktop).status_code == 422
    assert client.post(route, json={"filters": {"unknown": "value"}}, headers=desktop).status_code == 422
    with _analytics_lock:
        assert client.post(route, json={}, headers=desktop).status_code == 409

    archive = OfflineSessionArchive(archive_path)
    for index in range(201):
        _save(archive, _row(index))
    previous_bytes = archive_path.read_bytes()
    report = client.post(route, json={"filters": {"club_id": "club"}}, headers=desktop)
    assert report.status_code == 200
    assert report.json["physical_statistics"] is None
    group, = report.json["estimate_groups"]
    assert group["count"] == 201
    assert archive_path.read_bytes() == previous_bytes


def test_nondegenerate_dispersion_is_not_a_confidence_region(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    for index, point in enumerate([(-3, -1), (-3, 1), (3, -1), (3, 1)]):
        _save(archive, _row(index, point=point))
    group, = metric_archive_analytics(archive)["estimate_groups"]
    assert group["spread_ellipse"] == {"semi_axes_mm": [3., 1.], "major_angle_deg": 0.}
    assert group["axis_population_std_mm"] == [3., 1.]
    assert group["mean_radial_distance_mm"] == pytest.approx(10 ** .5)
    assert group["physically_validated"] is False


def test_face_origin_bands_use_exact_projected_distance_and_distinct_evidence(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    points = [(3., 4.), (6., 8.), (9., 12.), (15.01, 0.)]
    for index, point in enumerate(points):
        _save(archive, _row(index, point=point), _pair(index))
    _save(archive, _row("repeated", point=points[0]), _pair(0))
    _save(archive, _row("other-geometry", geometryRevision="b" * 64))
    _save(archive, _row("withheld", status="insufficient_contact_evidence", impact=None))

    report = metric_archive_analytics(archive)
    groups = {group["geometryRevision"]: group for group in report["estimate_groups"]}
    assert groups["a" * 64]["count"] == 4
    assert groups["a" * 64]["counts_within_face_origin_mm"] == {"5": 1, "10": 2, "15": 3}
    assert groups["a" * 64]["sessions"][0]["counts_within_face_origin_mm"] == {"5": 1, "10": 2, "15": 3}
    assert groups["b" * 64]["counts_within_face_origin_mm"] == {"5": 1, "10": 1, "15": 1}
    assert report["counts"]["repeat_evidence"] == 1
    assert report["counts"]["withheld"] == 1
    assert report["physical_statistics"] is None


def test_exact_point_cap_preserves_full_selected_cohort_and_heatmap(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    points = [(index / 91, -index / 77) for index in range(260)]
    for index, point in enumerate(points):
        _save(archive, _row(index, point=point), _pair(index))
    _save(archive, _row("repeated", point=points[-1]), _pair(259))
    _save(archive, _row("other-player", profile=_profile(player="visitor")))
    _save(archive, _row("withheld", status="insufficient_contact_evidence", impact=None))

    report = metric_archive_analytics(archive, {"player_id": "player"})
    group, = report["estimate_groups"]
    assert group["plotted_estimates"] == {
        "points_xy_mm_newest_saved_first": [list(point) for point in points[:3:-1]],
        "limit": 256, "truncated": True,
    }
    assert group["count"] == 260
    assert sum(map(sum, group["heatmap"]["counts_low_to_high_y"])) == 260
    assert group["mean_xy_mm"] == pytest.approx([129.5 / 91, -129.5 / 77])
    assert report["counts"]["repeat_evidence"] == 1
    assert report["counts"]["withheld"] == 1
    assert report["physical_statistics"] is None


def test_session_maps_share_group_grid_and_deduplicate_across_sessions(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    # The older duplicate is in a different session and must not enter either map.
    _save(archive, _row("repeat", session="third"), _pair("shot-259"))
    for ordinal in range(260):
        point = (-25.0, -10.0) if ordinal < 200 else (25.0, 10.0)
        _save(archive, _row(ordinal, point=point, session="first" if ordinal < 200 else "second"))
    _save(archive, _row("reject", session="third", point=(1000, 1000)))
    report = metric_archive_analytics(archive)
    group, = report["estimate_groups"]
    assert report["counts"]["repeat_evidence"] == 1
    assert report["counts"]["ineligible"] == 1
    assert group["plotted_estimates"]["truncated"]
    sessions = {row["session_id"]: row for row in group["sessions"]}
    assert set(sessions) == {"first", "second"}
    first, second = [sessions[label]["counts_low_to_high_y"] for label in ("first", "second")]
    assert first[1][1] == sum(map(sum, first)) == 200
    assert second[4][6] == sum(map(sum, second)) == 60
    assert group["heatmap"]["origin_xy_mm"] == [-40, -25]
    assert group["heatmap"]["cell_size_xy_mm"] == [10, pytest.approx(50 / 6)]
    assert group["heatmap"]["counts_low_to_high_y"] == [
        [left + right for left, right in zip(row_a, row_b, strict=True)]
        for row_a, row_b in zip(first, second, strict=True)
    ]
    assert report["physical_statistics"] is None


def test_live_plot_review_references_keep_exact_point_order_and_skip_excluded_rows(tmp_path):
    archive = OfflineSessionArchive(tmp_path / "shots.sqlite3")
    for index in range(4):
        shot = f"{index:032x}"
        result = _row(index, point=(float(index), 0.0), session="live")
        result["hypothesis_method"] = "automatic_optical_rim_and_approach_crossing"
        result["sensor_contact_time_known"] = False
        result["geometry_revision"] = result["geometryRevision"]
        fields = {"session_id": "live", "shot_id": shot, "player_id": "player", "club_id": "club",
                  "calibration_id": "lens-A", "measurement_status": "calibrated_input_estimate",
                  "physically_validated": False, "live_metric": result}
        if index != 2:
            fields["replay_recording_id"] = f"{index + 10:032x}"
        archive.save(fields, {"source": "media_foundation_live", "original_luma_sha256": _pair(index)},
                     kind="real_live")
        if index == 3:
            archive.exclude_false_live_registration("live", shot)
    [group] = metric_archive_analytics(archive, {"session_id": "live"})["estimate_groups"]
    plot = group["plotted_estimates"]
    assert plot["points_xy_mm_newest_saved_first"] == [[2., 0.], [1., 0.], [0., 0.]]
    assert plot["review_targets"] == [
        {"session_id": "live", "shot_id": f"{i:032x}", "replay_recording_id": None if i == 2 else f"{i+10:032x}"}
        for i in [2, 1, 0]
    ]
