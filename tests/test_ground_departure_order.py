"""Synthetic source evidence for conservative ground/ball departure ordering."""

from dataclasses import replace

import pytest

from openflight.camera.ground_departure_order import compare_ground_to_ball_departure
from openflight.camera.ground_impact import GroundObservation
from openflight.camera.ground_replay_evidence import GroundFrameOrigin


def _window():
    return tuple(
        GroundFrameOrigin("recording-1", i, 200 + i, f"{i:064x}", f"{100 + i:064x}", None)
        for i in range(10, 18)
    )


def _compare(cross=(11, 12), departure=(14, 16), **changes):
    window = _window()
    by_index = {row.frame_index: row for row in window}
    return compare_ground_to_ball_departure(**{
        "first_contact": GroundObservation("estimated", relation="after_ball", frame_bracket=cross, fraction=0.9),
        "verified_window": window,
        "crossing_sources": tuple(by_index[i] for i in cross),
        "observed_departure_sources": tuple(by_index[i] for i in departure),
        **changes,
    })


@pytest.mark.parametrize(("cross", "departure", "order"), [
    ((11, 12), (14, 16), "modeled_crossing_before_departure"),
    ((15, 16), (11, 14), "departure_before_modeled_crossing"),
    ((11, 12), (12, 14), "inconclusive"),
    ((15, 16), (11, 15), "inconclusive"),
    ((13, 14), (11, 16), "inconclusive"),
    ((13, 14), (13, 14), "inconclusive"),
])
def test_order_uses_disjoint_inclusive_intervals_not_spatial_relation(cross, departure, order):
    result = _compare(cross=cross, departure=departure)
    assert result.order == order
    assert result.physically_validated is False
    assert result.sensor_timing_verified is False


@pytest.mark.parametrize(("change", "reason"), [
    ({"first_contact": GroundObservation("no_crossing_in_model")}, "need_bound_modeled_sole_crossing"),
    ({"first_contact": GroundObservation("estimated", frame_bracket=(10, 11))}, "need_bound_modeled_sole_crossing"),
    ({"crossing_sources": None}, "need_bound_modeled_sole_crossing"),
    ({"observed_departure_sources": None}, "need_bound_observed_ball_departure"),
    ({"verified_window": ()}, "need_verified_original_window"),
])
def test_missing_or_unqualified_events_withhold(change, reason):
    result = _compare(**change)
    assert (result.order, result.reason) == ("inconclusive", reason)


@pytest.mark.parametrize(("field", "value"), [
    ("recording_id", "overhead-recording"),
    ("payload_sha256", "9" * 64),
    ("luminance_sha256", "9" * 64),
    ("delivery_sequence", 777),
])
def test_foreign_or_unbound_event_sources_withhold(field, value):
    a, b = _window()[4:6]
    result = _compare(observed_departure_sources=(replace(a, **{field: value}), b))
    assert (result.order, result.reason) == ("inconclusive", "event_sources_do_not_match_original_window")


@pytest.mark.parametrize(("field", "value", "reason"), [
    ("recording_id", "overhead-recording", "mixed_recording_evidence"),
    ("delivery_sequence", 777, "nonconsecutive_delivery_evidence"),
    ("frame_index", 99, "noncontiguous_original_frames"),
    ("duplicate_of_index", 10, "repeated_frame_evidence"),
    ("payload_sha256", f"{10:064x}", "repeated_frame_evidence"),
    ("luminance_sha256", f"{110:064x}", "repeated_frame_evidence"),
])
def test_gap_or_repeat_between_events_withholds(field, value, reason):
    window = _window()
    result = _compare(verified_window=(*window[:3], replace(window[3], **{field: value}), *window[4:]))
    assert (result.order, result.reason) == ("inconclusive", reason)


@pytest.mark.parametrize(("cross", "departure"), [
    ((11, 13), (14, 16)),
    ((12, 11), (14, 16)),
    ((11, 12), (16, 14)),
    ((11, 12), (14, 14)),
])
def test_invalid_interval_withholds(cross, departure):
    result = _compare(cross=cross, departure=departure)
    assert (result.order, result.reason) == ("inconclusive", "invalid_event_interval")
