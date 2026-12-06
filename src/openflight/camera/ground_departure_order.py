"""Compare a modeled sole crossing with observed ball departure in one replay."""

from dataclasses import dataclass, field
from typing import Literal

from .ground_impact import GroundObservation
from .ground_replay_evidence import GroundFrameOrigin, _window_issue

Order = Literal[
    "modeled_crossing_before_departure", "departure_before_modeled_crossing", "inconclusive"
]
_Endpoints = tuple[GroundFrameOrigin, GroundFrameOrigin]


@dataclass(frozen=True)
class GroundDepartureOrder:
    """Interval ordering, not observed contact or a sensor-timing assertion."""

    order: Order
    reason: str | None = None
    physically_validated: Literal[False] = field(init=False, default=False)
    sensor_timing_verified: Literal[False] = field(init=False, default=False)


def _indexes(endpoints: _Endpoints | None) -> tuple[int, int] | None:
    if (not isinstance(endpoints, tuple) or len(endpoints) != 2
            or not all(isinstance(endpoint, GroundFrameOrigin) for endpoint in endpoints)):
        return None
    return endpoints[0].frame_index, endpoints[1].frame_index


def _source_issue(window, crossing_sources, departure_sources):
    if len(window) < 2 or not all(isinstance(origin, GroundFrameOrigin) for origin in window):
        return "need_verified_original_window"
    issue = _window_issue(window)
    if issue is not None:
        return issue
    by_index = {origin.frame_index: origin for origin in window}
    if any(by_index.get(origin.frame_index) != origin
           for sources in (crossing_sources, departure_sources) for origin in sources):
        return "event_sources_do_not_match_original_window"
    crossing, departure = _indexes(crossing_sources), _indexes(departure_sources)
    if crossing[1] != crossing[0] + 1 or departure[1] <= departure[0]:
        return "invalid_event_interval"
    return None


def compare_ground_to_ball_departure(
    first_contact: GroundObservation | None,
    *,
    verified_window: tuple[GroundFrameOrigin, ...],
    crossing_sources: _Endpoints | None,
    observed_departure_sources: _Endpoints | None,
) -> GroundDepartureOrder:
    """Use inclusive brackets from the same verified original stream and frame window.

    Supply the existing first-sole-crossing estimate with its exact sources,
    and separately qualified stationary/moving ball observations, not a trigger
    or a disappearance. The caller must verify source bytes and event evidence;
    this helper checks their consistency with original delivery order. It
    neither compares timestamps nor uses modeled interpolation fractions.
    """
    crossing = _indexes(crossing_sources)
    departure = _indexes(observed_departure_sources)
    if (first_contact is None or first_contact.status != "estimated"
            or crossing is None or first_contact.frame_bracket != crossing):
        return GroundDepartureOrder("inconclusive", "need_bound_modeled_sole_crossing")
    if departure is None:
        return GroundDepartureOrder("inconclusive", "need_bound_observed_ball_departure")
    issue = _source_issue(verified_window, crossing_sources, observed_departure_sources)
    if issue is not None:
        return GroundDepartureOrder("inconclusive", issue)
    if crossing[1] < departure[0]:
        return GroundDepartureOrder("modeled_crossing_before_departure")
    if departure[1] < crossing[0]:
        return GroundDepartureOrder("departure_before_modeled_crossing")
    return GroundDepartureOrder("inconclusive", "event_intervals_overlap_or_touch")
