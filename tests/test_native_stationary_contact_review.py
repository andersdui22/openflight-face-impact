"""Static optical priors remain separate from adjacent departure originals."""

from hashlib import sha256
from types import SimpleNamespace

import pytest
from test_real_shot_live_metric import _native_sample, _scene

from openflight.camera.native_stationary_contact_review import review_native_stationary_contact
from openflight.camera.real_shot_live_metric import estimate_live_metric


def _address_scene(curved):
    profile, records, report, shot = _scene(curved, fast=True)
    for index, frame, _ in records:
        frame.driver_sample = _native_sample(index + 201)
    address_ball = report["frames"][0]["ball"]
    shot["lock_frame_index"] = 5
    shot["ball_lock_px"] = [address_ball["x"], address_ball["y"]]
    for index in (7, 6, 5):
        original = records[-2][1].image.copy()
        original[original == 245] = 26
        original[original == 195] = 195 + index
        records.insert(0, (index, SimpleNamespace(
            image=original, driver_sample=_native_sample(index + 201),
        ), False))
        report["frames"].insert(0, {
            "index": index, "duplicate": False, "ball_source": "configured", "ball": address_ball.copy(),
        })
    return profile, records, report, shot


@pytest.mark.parametrize("curved", (False, True))
def test_three_independent_address_ranges_cross_check_without_mutating_contact(curved):
    data = _address_scene(curved)
    baseline = estimate_live_metric(*data, native_media_foundation=True)
    result = review_native_stationary_contact(*data, max_center_delta_mm=10.)
    assert result.address_frames == (5, 6, 7)
    assert result.address_original_luma_sha256 == tuple(sha256(frame.image).hexdigest() for _, frame, _ in data[1][:3])
    assert result.address_center_spread_mm < 1e-4
    assert 0 < result.address_to_last_stationary_delta_mm < 10.
    assert result.endpoint_chord_impact.x_mm == baseline["impact"]["x_mm"]
    assert estimate_live_metric(*data, native_media_foundation=True) == baseline
    assert not result.sensor_contact_time_known
    assert not result.physically_validated


def test_bad_delivery_or_unconfirmed_optical_support_abstains():
    data = _address_scene(False)
    data[1][1][1].driver_sample = _native_sample(250)
    with pytest.raises(ValueError, match="consecutive"):
        review_native_stationary_contact(*data, max_center_delta_mm=10.)
    data = _address_scene(False)
    data[1][1][1].image[:] = data[1][0][1].image
    with pytest.raises(ValueError, match="identical"):
        review_native_stationary_contact(*data, max_center_delta_mm=10.)
    data = _address_scene(False)
    with pytest.raises(ValueError, match="disagree in depth"):
        review_native_stationary_contact(*data, max_center_delta_mm=.01)


def test_address_verification_cannot_reuse_endpoint_luminance_under_another_delivery_index():
    profile, records, report, shot = _address_scene(False)
    records[-2][1].image = records[0][1].image.copy()
    # Valid-looking intervening deliveries and saved duplicate flags do not
    # make identical luminance an independent observation.
    assert records[0][1].driver_sample != records[-2][1].driver_sample
    with pytest.raises(ValueError, match="Address and departure originals share identical luminance"):
        review_native_stationary_contact(profile, records, report, shot, max_center_delta_mm=10.)
