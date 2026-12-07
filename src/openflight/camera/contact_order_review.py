"""Qualitative ball/ground ordering from explicit, comparable contact evidence."""

from dataclasses import dataclass, field
from math import isfinite
from typing import Literal

Order = Literal["ball_first", "ground_first", "no_ground_contact", "inconclusive"]
Evidence = Literal["ball_contact_bound_from_departure", "observed_mat_contact", "geometry_overlap"]


@dataclass(frozen=True)
class ContactBracket:
    """Bounded occurrence in one ordered exposure stream or qualified common clock."""

    clock_id: str
    earliest: float
    latest: float
    evidence: Evidence


@dataclass(frozen=True)
class ContactFreeWindow:
    """A separately reviewed continuous clear sole, not sampled positive distances alone."""

    clock_id: str
    start: float
    end: float
    continuous_observation: bool
    lower_clearance_mm: float


@dataclass(frozen=True)
class GroundContactOrder:
    """Ordering without asserting physical certification or a low point."""

    order: Order
    reason: str | None = None
    physically_validated: Literal[False] = field(init=False, default=False)


def _interval(clock, lo, hi):
    return isinstance(clock, str) and bool(clock) and isfinite(lo) and isfinite(hi) and lo <= hi


def _covers_with_clearance(clear, clock, start, end):
    return (
        clear is not None
        and clear.clock_id == clock
        and _interval(clear.clock_id, clear.start, clear.end)
        and clear.continuous_observation is True
        and clear.start <= start <= end <= clear.end
        and isfinite(clear.lower_clearance_mm)
        and clear.lower_clearance_mm > 0
    )


def _review_brackets(ball, mat, clear):
    if mat.evidence != "observed_mat_contact":
        return GroundContactOrder("inconclusive", "mat_contact_was_not_observed")
    if mat.clock_id != ball.clock_id or not _interval(mat.clock_id, mat.earliest, mat.latest):
        return GroundContactOrder("inconclusive", "contact_clocks_are_not_comparable")
    if _covers_with_clearance(clear, mat.clock_id, mat.earliest, mat.latest):
        return GroundContactOrder("inconclusive", "mat_contact_conflicts_with_continuous_clearance")
    if ball.latest < mat.earliest:
        return GroundContactOrder("ball_first")
    if mat.latest < ball.earliest:
        return GroundContactOrder("ground_first")
    return GroundContactOrder("inconclusive", "contact_intervals_overlap")


def review_contact_order(
    ball: ContactBracket | None,
    mat: ContactBracket | None,
    *,
    shot_window: tuple[float, float],
    clear: ContactFreeWindow | None = None,
) -> GroundContactOrder:
    """Refuse overlap-only ground estimates and unqualified timing comparisons.

    The caller must bound ball contact conservatively from departure evidence.
    A raw departure bracket is not automatically a contact bound. For a
    single camera the bounds can be exposure order coordinates; do not pass
    host delivery clocks from separate cameras as a shared time coordinate.
    """
    if (
        ball is None or ball.evidence != "ball_contact_bound_from_departure"
        or not _interval(ball.clock_id, ball.earliest, ball.latest)
        or not _interval(ball.clock_id, *shot_window)
        or not shot_window[0] <= ball.earliest <= ball.latest <= shot_window[1]
    ):
        return GroundContactOrder("inconclusive", "no_resolved_ball_departure")
    if mat is not None:
        inside_shot = shot_window[0] <= mat.earliest <= mat.latest <= shot_window[1]
        if mat.clock_id == ball.clock_id and not inside_shot:
            return GroundContactOrder("inconclusive", "ground_candidate_outside_shot_window")
        return _review_brackets(ball, mat, clear)
    if _covers_with_clearance(clear, ball.clock_id, *shot_window):
        return GroundContactOrder("no_ground_contact")
    return GroundContactOrder("inconclusive", "no_independent_contact_or_continuous_clearance")
