"""Known intervals for contact ordering; point estimates are never observation."""

from dataclasses import replace

import pytest

from openflight.camera.contact_order_review import (
    ContactBracket,
    ContactFreeWindow,
    review_contact_order,
)

BALL = ContactBracket("elp", 12, 14, "ball_contact_bound_from_departure")
WINDOW = (5, 23)


@pytest.mark.parametrize(
    ("bounds", "expected"), [((15, 17), "ball_first"), ((6, 11), "ground_first"),
                             ((13, 16), "inconclusive"), ((14, 14), "inconclusive"),
                             ((1, 4), "inconclusive")],
)
def test_requires_strict_order_of_complete_intervals(bounds, expected):
    mat = ContactBracket("elp", *bounds, "observed_mat_contact")
    result = review_contact_order(BALL, mat, shot_window=WINDOW)
    assert result.order == expected
    assert not result.physically_validated


def test_geometric_crossing_destroyed_timing_and_absence_do_not_certify_order():
    mat = ContactBracket("elp", 6, 11, "geometry_overlap")
    assert review_contact_order(BALL, mat, shot_window=WINDOW).reason == "mat_contact_was_not_observed"
    independent = replace(mat, clock_id="overhead", evidence="observed_mat_contact")
    assert review_contact_order(BALL, independent, shot_window=WINDOW).reason == "contact_clocks_are_not_comparable"
    assert review_contact_order(BALL, None, shot_window=WINDOW).order == "inconclusive"
    assert review_contact_order(None, independent, shot_window=WINDOW).order == "inconclusive"


def test_full_continuous_clearance_is_a_distinct_evidence_case():
    clear = ContactFreeWindow("elp", 4, 24, True, 2.0)
    assert review_contact_order(BALL, None, shot_window=WINDOW, clear=clear).order == "no_ground_contact"
    for insufficient in (
        replace(clear, continuous_observation=False), replace(clear, end=20),
        replace(clear, lower_clearance_mm=0.0), replace(clear, clock_id="second"),
    ):
        assert review_contact_order(BALL, None, shot_window=WINDOW, clear=insufficient).order == "inconclusive"


@pytest.mark.parametrize("bounds", [(6, 11), (15, 17)])
def test_direct_mat_candidate_conflicting_with_independent_clearance_is_inconclusive(bounds):
    mat = ContactBracket("elp", *bounds, "observed_mat_contact")
    clear = ContactFreeWindow("elp", bounds[0] - 1, bounds[1] + 1, True, 2.0)
    result = review_contact_order(BALL, mat, shot_window=WINDOW, clear=clear)
    assert result.order == "inconclusive"
    assert result.reason == "mat_contact_conflicts_with_continuous_clearance"
    assert not result.physically_validated


def test_partial_or_separate_clearance_does_not_contradict_a_mat_candidate():
    mat = ContactBracket("elp", 15, 18, "observed_mat_contact")
    base = ContactFreeWindow("elp", 14, 17, True, 2.0)
    for nonconflicting in (
        base, replace(base, end=20, clock_id="second"),
        replace(base, end=20, continuous_observation=False),
        replace(base, end=20, lower_clearance_mm=0.0),
    ):
        result = review_contact_order(BALL, mat, shot_window=WINDOW, clear=nonconflicting)
        assert result.order == "ball_first"
        assert not result.physically_validated
