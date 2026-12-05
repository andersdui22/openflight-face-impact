"""Traced rates are measured on the host without assigning sensor timing."""

import pytest

from openflight.camera.native_payload_cadence import traced_payload_host_cadence
from openflight.camera.windows_usb import WindowsUsbCamera


def _sample(ms, sequence, digest, *, gap=False):
    return ms * 1_000_000, {
        "delivery_sequence": sequence, "discontinuity": gap,
        "python_received_sha256": digest, "sample_time_100ns": 0,
    }


def test_reports_unique_and_delivered_rate_over_same_host_window():
    # The driver stream time is intentionally equal for all five samples.
    samples = [_sample(ms, seq, digest) for seq, (ms, digest) in enumerate(
        ((0, "A"), (0, "A"), (50, "B"), (75, "A"), (125, "C")), 1
    )]
    expected = {"frames": 5, "unique_payloads": 3, "host_window_ms": 125,
                "host_deliveries_per_second": 32, "new_payloads_per_second": 16}
    assert traced_payload_host_cadence(samples) == expected
    camera = WindowsUsbCamera()
    camera._timing_samples.extend(samples)  # pylint: disable=protected-access
    assert camera.native_diagnostics["payload_host_cadence"] == expected


def test_repeated_payloads_never_count_as_separate_content_arrivals():
    result = traced_payload_host_cadence([_sample(ms, i, "A") for i, ms in enumerate((0, 50, 100))])
    assert result["host_deliveries_per_second"] == 20
    assert result["new_payloads_per_second"] == 0


@pytest.mark.parametrize("old", (
    [(-8_000_000_000, None)],
    [_sample(-500, 7, "pre-gap")],
    [_sample(30, 10, "host-clock-went-backward")],
))
def test_uses_only_uninterrupted_latest_suffix(old):
    items = [*old, _sample(0, 11, "A"), _sample(60, 12, "A"), _sample(120, 13, "B")]
    result = traced_payload_host_cadence(items)
    assert result["frames"] == 3 and result["host_window_ms"] == 120
    assert result["new_payloads_per_second"] == pytest.approx(1000 / 120)


def test_driver_discontinuity_discards_older_trace_but_not_first_new_sample():
    items = [_sample(-100, 10, "prior"), _sample(0, 11, "A", gap=True),
             _sample(60, 12, "A"), _sample(120, 13, "B")]
    assert traced_payload_host_cadence(items)["frames"] == 3


@pytest.mark.parametrize("items", (
    [], [(0, None)], [_sample(0, 10, "A"), _sample(1, 11, "B"), _sample(2, 12, "C")],
    [_sample(0, 10, "A"), _sample(90, 11, "B"), _sample(100, 12, None)],
))
def test_unknown_or_brief_trace_does_not_invent_a_rate(items):
    assert traced_payload_host_cadence(items) is None
