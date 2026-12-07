"""Actual native contact gates before radial size stress on generated raw pixels."""

import pytest
from test_live_contact_model_comparison import _native_scene

from openflight.camera.live_native_rim_size_review import review_native_rim_size
from openflight.camera.real_shot_live_metric import estimate_live_metric

# pylint: disable=protected-access


@pytest.mark.parametrize("curved", (False, True))
def test_four_radial_scenarios_leave_the_baseline_unchanged(curved):
    scene = _native_scene(curved)
    expected = estimate_live_metric(*scene, native_media_foundation=True)
    value = review_native_rim_size(*scene)
    assert value.frame_indexes == (8, 9)
    assert value.delivery_sequences == (209, 210)
    assert len(set(value.original_luma_sha256)) == 2
    assert value.baseline.x_mm == expected["impact"]["x_mm"]
    assert value.baseline.y_mm == expected["impact"]["y_mm"]
    assert 0 <= value.supported <= value.attempted == 4
    assert (value.largest_supported_shift_mm is None) == (value.supported == 0)
    assert value.supported > 0
    assert 2.0 < value.largest_supported_shift_mm < 5.0
    assert value.physically_validated is value.sensor_contact_time_known is False
    assert estimate_live_metric(*scene, native_media_foundation=True) == expected


@pytest.mark.parametrize("failure,reason", [
    ("missing", "strong observed"),
    ("no_crossing", "unique approaching"),
])
def test_radial_sensitivity_never_replaces_missing_or_unsupported_inputs(failure, reason):
    with pytest.raises(ValueError, match=reason):
        review_native_rim_size(*_native_scene(False, failure))


@pytest.mark.parametrize("curved", (False, True))
def test_original_rim_quadrant_omissions_are_separate_from_one_pixel_stress(curved):
    scene = _native_scene(curved)
    expected = estimate_live_metric(*scene, native_media_foundation=True)
    value = review_native_rim_size(*scene)
    assert value.sector_omissions.attempted == 8
    assert 0 < value.sector_omissions.supported <= 8
    assert value.sector_omissions.largest_supported_shift_mm < 2.0
    assert value.baseline.x_mm == expected["impact"]["x_mm"]
    assert value.baseline.y_mm == expected["impact"]["y_mm"]
    assert value.attempted == 4
    assert value.physically_validated is value.sensor_contact_time_known is False
    assert estimate_live_metric(*scene, native_media_foundation=True) == expected
