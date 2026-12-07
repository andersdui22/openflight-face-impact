"""Conservative software admission policy for motion-aware multiview input."""

from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class SyncAnchor:
    """One event timed on both clocks, with uncertainty in reference ns."""

    event_id: str
    device_ns: int
    reference_ns: int
    uncertainty_ns: int


@dataclass(frozen=True)
class ExposureClock:
    """Caller-supplied evidence; this gate cannot authenticate external measurements."""

    camera_id: str
    reference_clock_id: str
    evidence_source: str
    provenance: str
    fit: tuple[SyncAnchor, ...]
    held_out: tuple[SyncAnchor, ...]


@dataclass(frozen=True)
class Exposure:
    """First and last exposure times in the camera clock, not frame arrival."""

    camera_id: str
    start_ns: int
    end_ns: int
    uncertainty_ns: int


def _integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _documented(value):
    return isinstance(value, str) and bool(value.strip())


def _check_anchor(anchor):
    if (
        not isinstance(anchor, SyncAnchor)
        or not _documented(anchor.event_id)
        or not all(
            _integer(v) and v >= 0
            for v in (
                anchor.device_ns,
                anchor.reference_ns,
                anchor.uncertainty_ns,
            )
        )
    ):
        raise ValueError("Invalid synchronization anchor")


def _sorted_anchors(anchors):
    for anchor in anchors:
        _check_anchor(anchor)
    ordered = sorted(anchors, key=lambda anchor: anchor.device_ns)
    if any(
        left.device_ns >= right.device_ns or left.reference_ns >= right.reference_ns
        for left, right in zip(ordered, ordered[1:])
    ):
        raise ValueError("Synchronization anchors must be distinct and chronological")
    return ordered


def _exposure_bounds(clock, exposure, min_span_ns, max_anchor_error_ns):
    if clock.evidence_source not in (
        "hardware_exposure_trigger",
        "independent_optical_exposure_reference",
    ) or not all(
        _documented(value)
        for value in (
            clock.camera_id,
            clock.reference_clock_id,
            clock.provenance,
        )
    ):
        raise ValueError("Required documented exposure evidence; arrival clocks are insufficient")
    if len(clock.fit) < 3 or len(clock.held_out) < 3:
        raise ValueError("Require three fit anchors and three independent held-out anchors")
    fit, held = _sorted_anchors(clock.fit), _sorted_anchors(clock.held_out)
    combined = _sorted_anchors([*fit, *held])
    if len({anchor.event_id for anchor in combined}) != len(combined):
        raise ValueError("Fit and held-out events must be independent")
    first = max(fit[0].device_ns, held[0].device_ns)
    last = min(fit[-1].device_ns, held[-1].device_ns)
    if last - first < min_span_ns:
        raise ValueError("Fit and held-out data do not span enough common exposure time")
    _check_interval(clock, exposure, first, last)
    scale, offset = _affine(fit)
    mapping_error = max(
        abs(scale * anchor.device_ns + offset - anchor.reference_ns) + anchor.uncertainty_ns
        for anchor in combined
    )
    if mapping_error > max_anchor_error_ns:
        raise ValueError("Fit or held-out accuracy exceeds the allowed clock error")
    guard = mapping_error + scale * exposure.uncertainty_ns
    return (scale * exposure.start_ns + offset - guard, scale * exposure.end_ns + offset + guard)


def _check_interval(clock, exposure, first, last):
    if (
        exposure.camera_id != clock.camera_id
        or not all(
            _integer(v) and v >= 0
            for v in (
                exposure.start_ns,
                exposure.end_ns,
                exposure.uncertainty_ns,
            )
        )
        or not first
        <= exposure.start_ns - exposure.uncertainty_ns
        < exposure.end_ns + exposure.uncertainty_ns
        <= last
        or exposure.start_ns >= exposure.end_ns
    ):
        raise ValueError(
            "Exposure interval is invalid or would extrapolate beyond verified anchors"
        )


def _affine(fit):
    count = len(fit)
    origin = fit[0]
    coordinates = [
        (anchor.device_ns - origin.device_ns, anchor.reference_ns - origin.reference_ns)
        for anchor in fit
    ]
    mx = Fraction(sum(x for x, _ in coordinates), count)
    my = Fraction(sum(y for _, y in coordinates), count)
    scale = sum((x - mx) * (y - my) for x, y in coordinates) / sum(
        (x - mx) ** 2 for x, _ in coordinates
    )
    if scale <= 0:
        raise ValueError("Exposure clocks must run forward")
    return scale, origin.reference_ns + my - scale * (origin.device_ns + mx)


def admit_exposure_pair(
    clocks: tuple[ExposureClock, ExposureClock],
    exposures: tuple[Exposure, Exposure],
    *,
    min_span_ns: int,
    max_anchor_error_ns: int,
    max_separation_ns: int,
) -> dict:
    """Admit only when every pair of plausible exposure times meets the budget.

    The error allowance is empirical over the bracketed sync observations;
    successful admission is not a physical synchronization certificate.
    """
    if not all(
        _integer(v) and v > 0
        for v in (
            min_span_ns,
            max_anchor_error_ns,
            max_separation_ns,
        )
    ):
        raise ValueError("Provide positive timing budgets in integer nanoseconds")
    if (
        len(clocks) != 2
        or len(exposures) != 2
        or clocks[0].camera_id == clocks[1].camera_id
        or clocks[0].reference_clock_id != clocks[1].reference_clock_id
    ):
        raise ValueError("Use two distinct cameras on the same independent reference clock")
    limits = [
        _exposure_bounds(clock, exposure, min_span_ns, max_anchor_error_ns)
        for clock, exposure in zip(clocks, exposures)
    ]
    first_events = {anchor.event_id: anchor for anchor in (*clocks[0].fit, *clocks[0].held_out)}
    for anchor in (*clocks[1].fit, *clocks[1].held_out):
        prior = first_events.get(anchor.event_id)
        if (
            prior is not None
            and abs(prior.reference_ns - anchor.reference_ns)
            > prior.uncertainty_ns + anchor.uncertainty_ns
        ):
            raise ValueError("The same synchronization event disagrees on the reference clock")
    (left_start, left_end), (right_start, right_end) = limits
    worst_case = max(left_end - right_start, right_end - left_start)
    ceiling_ns = -(-worst_case.numerator // worst_case.denominator)
    if ceiling_ns > max_separation_ns:
        raise ValueError("Exposure intervals and clock uncertainty exceed the alignment budget")
    return {
        "status": "admitted_documented_exposure_pair",
        "worst_case_separation_ns": ceiling_ns,
        "reference_clock_id": clocks[0].reference_clock_id,
        "physically_validated": False,
    }
