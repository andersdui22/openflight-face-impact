"""Synthetic timing-policy tests; no camera is synchronized or validated."""

from dataclasses import replace

import pytest

from openflight.camera.multiview_exposure_gate import (
    Exposure,
    ExposureClock,
    SyncAnchor,
    admit_exposure_pair,
)


def _clock(camera, offset, drift=0):
    def anchor(i):
        return SyncAnchor(
            str(i), (10_000 - drift) * i + offset, 10_000_000_000_000_000 + 10_000 * i, 5
        )

    return ExposureClock(
        camera,
        "independent-reference",
        "hardware_exposure_trigger",
        "synthetic input",
        tuple(anchor(i) for i in [0, 3, 5]),
        tuple(anchor(i) for i in [1, 2, 4]),
    )


def _inputs():
    cameras = _clock("1", 0), _clock("2", 900, 2)
    shots = Exposure("1", 30_000, 30_040, 2), Exposure("2", 30_894, 30_934, 2)
    return cameras, shots


def _admit(cameras, shots, max_separation_ns=55):
    return admit_exposure_pair(
        cameras,
        shots,
        min_span_ns=20_000,
        max_anchor_error_ns=12,
        max_separation_ns=max_separation_ns,
    )


def test_offset_and_drift_use_independent_anchors_in_reference_clock():
    cameras, shots = _inputs()
    result = _admit(cameras, shots)
    assert result == {
        "status": "admitted_documented_exposure_pair",
        "worst_case_separation_ns": 55,
        "reference_clock_id": "independent-reference",
        "physically_validated": False,
    }


@pytest.mark.parametrize("source", ["host_arrival", "media_foundation_delivery", "nominal_fps"])
def test_does_not_accept_arrival_or_nominal_cadence(source):
    cameras, shots = _inputs()
    with pytest.raises(ValueError, match="arrival clocks"):
        _admit((cameras[0], replace(cameras[1], evidence_source=source)), shots)


def test_rejects_repeated_anchors_and_unchecked_extrapolation():
    cameras, shots = _inputs()
    with pytest.raises(ValueError, match="distinct"):
        _admit((cameras[0], replace(cameras[1], held_out=cameras[1].fit)), shots)
    with pytest.raises(ValueError, match="independent"):
        held = cameras[1].held_out
        _admit(
            (cameras[0], replace(cameras[1], held_out=(replace(held[0], event_id="0"), *held[1:]))),
            shots,
        )
    with pytest.raises(ValueError, match="extrapolate"):
        _admit(cameras, (replace(shots[0], start_ns=10_001, end_ns=10_040), shots[1]))


def test_rejects_bad_held_out_error_or_span():
    cameras, shots = _inputs()
    first, second, third = cameras[0].held_out
    with pytest.raises(ValueError, match="accuracy"):
        _admit(
            (
                replace(cameras[0], held_out=(first, replace(second, uncertainty_ns=20), third)),
                cameras[1],
            ),
            shots,
        )
    with pytest.raises(ValueError, match="span"):
        _admit(
            (
                replace(
                    cameras[0],
                    held_out=(
                        first,
                        second,
                        replace(
                            third,
                            device_ns=22_000,
                            reference_ns=10_000_000_000_022_000,
                        ),
                    ),
                ),
                cameras[1],
            ),
            shots,
        )


def test_rejects_mismatched_clocks_overlong_intervals_and_uncertainty():
    cameras, shots = _inputs()
    with pytest.raises(ValueError, match="same independent"):
        _admit((cameras[0], replace(cameras[1], reference_clock_id="other")), shots)
    with pytest.raises(ValueError, match="alignment budget"):
        _admit(cameras, shots, max_separation_ns=54)
    with pytest.raises(ValueError, match="alignment budget"):
        _admit(cameras, (shots[0], replace(shots[1], end_ns=31_020)))
    with pytest.raises(ValueError, match="alignment budget"):
        _admit(cameras, (shots[0], replace(shots[1], uncertainty_ns=3)))


def test_rejects_affine_consistent_clocks_that_disagree_on_shared_events():
    cameras, shots = _inputs()
    fit = tuple(replace(a, reference_ns=a.reference_ns + 15) for a in cameras[1].fit)
    held = tuple(replace(a, reference_ns=a.reference_ns + 15) for a in cameras[1].held_out)
    with pytest.raises(ValueError, match="same synchronization event"):
        _admit((cameras[0], replace(cameras[1], fit=fit, held_out=held)), shots, 100)
