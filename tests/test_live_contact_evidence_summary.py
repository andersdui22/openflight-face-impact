"""Endpoint summaries never supply missing observations or reclassify estimates."""

import pytest

from openflight.camera.live_contact_evidence_summary import summarize_contact_evidence


@pytest.mark.parametrize("size", (4, 5))
def test_preserves_distinct_evidence_classes_for_exact_departure_endpoints(size):
    labels = ["observed"] * (size - 2) + ["weak_observed", "estimated"]
    shot = {"local_clubhead": {"marker_count": size, "frames": [
        {"index": i, "observed": [True] * (size - 1) + [False], "marker_evidence": labels}
        for i in (38, 40, 41, 43)
    ]}}
    rows = [{"index": i, "duplicate": False, "ball_source": src}
            for i, src in ((38, "configured"), (40, "dim_ir"), (41, "ambiguous"))]
    result = summarize_contact_evidence(
        [(i, object(), False) for i in (38, 40, 41)], {"frames": rows}, shot,
        [40, 41], metric_profile_ready=True,
    )
    assert result == {
        "schema": "openflight-live-contact-evidence-v1", "metric_profile_ready": True,
        "endpoints": [
            {"frame_index": i, "frame_state": "distinct_original", "ball_localization": src,
             "marker_evidence": {"strong_observed": size - 2, "weak_observed": 1, "estimated": 1}}
            for i, src in ((40, "dim_ir"), (41, "ambiguous"))
        ],
    }


@pytest.mark.parametrize("duplicate_in_archive", (True, False))
def test_never_attributes_evidence_to_duplicate_or_missing_frame(duplicate_in_archive):
    labels = ["observed"] * 4
    rows = [{"index": 4, "duplicate": duplicate_in_archive, "ball_source": "configured"},
            {"index": 5, "duplicate": False, "ball_source": "configured"}]
    shot = {"local_clubhead": {"marker_count": 4, "frames": [
        {"index": 4, "observed": [True] * 4, "marker_evidence": labels}
    ]}}
    result = summarize_contact_evidence(
        [(4, object(), not duplicate_in_archive)], {"frames": rows}, shot,
        [4, 5], metric_profile_ready=False,
    )
    assert result["endpoints"] == [
        {"frame_index": i, "frame_state": state, "ball_localization": "unavailable",
         "marker_evidence": None} for i, state in ((4, "duplicate"), (5, "unavailable"))
    ]
    assert not result["metric_profile_ready"]


@pytest.mark.parametrize("marker_row", (
    None,
    {"observed": [True] * 4},
    {"observed": [True] * 4, "marker_evidence": ["observed"] * 3 + ["estimated"]},
    {"observed": [True] * 3 + [False], "marker_evidence": ["observed"] * 4},
    {"observed": [True] * 3, "marker_evidence": ["observed"] * 3},
))
def test_absent_or_inconsistent_marker_evidence_is_unknown_not_zero(marker_row):
    shot = None if marker_row is None else {"local_clubhead": {
        "marker_count": 4, "frames": [{"index": 4, **marker_row}],
    }}
    endpoint = summarize_contact_evidence(
        [(4, object(), False)], {"frames": [{"index": 4, "duplicate": False,
                                            "ball_source": "not_detected"}]},
        shot, [4, 5], metric_profile_ready=False,
    )["endpoints"][0]
    assert endpoint == {"frame_index": 4, "frame_state": "distinct_original",
                        "ball_localization": "not_detected", "marker_evidence": None}


def test_gap_summary_distinguishes_recorded_ambiguous_repeat_and_unavailable_frames():
    rows = [
        {"index": 10, "duplicate": False, "ball_source": "configured"},
        {"index": 11, "duplicate": False, "ball_source": "ambiguous"},
        {"index": 12, "duplicate": True, "ball_source": "configured"},
        {"index": 14, "duplicate": False, "ball_source": "configured"},
    ]
    evidence = summarize_contact_evidence(
        [(10, object(), False), (11, object(), False), (12, object(), True), (14, object(), False)],
        {"frames": rows}, None, [10, 14], metric_profile_ready=False,
    )
    gap = evidence["intervening_frames"]
    assert gap["count"] == 3 and not gap["truncated"]
    assert [(row["frame_index"], row["frame_state"], row["ball_localization"]) for row in gap["rows"]] == [
        (11, "distinct_original", "ambiguous"),
        (12, "duplicate", "unavailable"),
        (13, "unavailable", "unavailable"),
    ]


def test_large_gap_summary_is_bounded_and_does_not_invent_observations():
    evidence = summarize_contact_evidence([], {"frames": []}, None, [2, 200_000], metric_profile_ready=False)
    gap = evidence["intervening_frames"]
    assert gap["count"] == 199_997 and gap["truncated"]
    assert len(gap["rows"]) == 8
    for row in gap["rows"]:
        assert row["frame_state"] == "unavailable"
        assert row["ball_localization"] == "unavailable"
        assert row["marker_evidence"] is None


def test_optical_review_distinguishes_real_edge_candidate_from_dim_enlarged_patch():
    from types import SimpleNamespace

    import cv2 as cv
    import numpy as np

    from openflight.camera.live_contact_evidence_summary import add_withheld_optical_review

    clean = np.full((180, 260), 28, np.uint8)
    cv.circle(clean, (118, 79), 24, 155, -1)
    dim = np.full_like(clean, 29)
    cv.circle(dim, (118, 79), 43, 40, -1)
    observed = [(10, SimpleNamespace(image=clean), False), (11, SimpleNamespace(image=dim), False),
                (12, SimpleNamespace(image=clean), True)]
    report = {"frames": [
        {"index": i, "duplicate": duplicate, "ball_source": src, "ball": {"x": 118., "y": 79., "radius": radius}}
        for i, duplicate, src, radius in [
            (10, False, "configured", 24.), (11, False, "dim_ir", 43.), (12, True, "configured", 24.)
        ]
    ]}
    shot = {"ball_lock_radius_px": 24., "local_clubhead": {"frames": []}}
    result = summarize_contact_evidence(observed, report, shot, [10, 12], metric_profile_ready=False)
    add_withheld_optical_review(result, observed, report, shot)
    first, duplicate = result["endpoints"]
    assert first["optical_review"]["status"] == "candidate_requires_review"
    assert first["optical_review"]["sample_count"] >= 16
    assert "optical_review" not in duplicate
    [middle] = result["intervening_frames"]["rows"]
    assert middle["optical_review"] == {
        "track_radius_px": 43., "address_track_radius_px": 24., "status": "withheld",
        "reason": "Insufficient independent ball-to-background contrast",
    }


def test_saved_trace_distinguishes_observed_and_estimated_pixels_and_repeated_luma():
    from types import SimpleNamespace
    from openflight.camera.live_contact_evidence_summary import saved_tracking_trace

    sample = SimpleNamespace(host_timestamp_ns=123, driver_sample={"delivery_sequence": 9, "sample_time_100ns": 10})
    ball = {"x": 74.2, "y": 45.1, "radius": 8.5}
    report = {"frames": [
        {"index": 4, "ball": ball, "ball_source": "configured"},
        {"index": 5, "ball": ball, "ball_source": "configured"},
    ]}
    shot = {"local_clubhead": {"frames": [
        {"index": 4, "positions_px": [(1, 2), (3, 4), (5, 6)], "observed": [True, True, False],
         "marker_evidence": ["observed", "weak_observed", "estimated"]},
        {"index": 5, "positions_px": [(1, 2)], "observed": [True]},
    ]}}
    trace = saved_tracking_trace([(4, sample, False), (5, sample, True)], report, shot)
    first, repeat = trace["frames"]
    assert trace["sensor_exposure_timing_verified"] is False
    assert trace["marker_slots_are_physical_ids"] is False
    assert first["host_arrival_ns"] == 123 and first["driver_sample_time_100ns"] == 10
    assert first["ball_observation_px"] == ball
    assert first["marker_observations"] == [
        {"slot": 1, "xy_px": [1., 2.], "quality": "observed"},
        {"slot": 2, "xy_px": [3., 4.], "quality": "weak"},
    ]
    assert first["estimated_markers"] == [{"slot": 3, "xy_px": [5., 6.]}]
    assert repeat["duplicate_luminance"] and repeat["ball_observation_px"] is None
    assert not repeat["marker_observations"] and not repeat["estimated_markers"]
