"""Known synthetic native images, not physical accuracy or timing evidence."""

from hashlib import sha256

import pytest
from test_real_shot_live_metric import _native_sample, _native_single_address_scene, _scene

from openflight.camera.live_subpixel_ball_review import review_native_subpixel_ball
from openflight.camera.real_shot_live_metric import estimate_live_metric


def _native(scene):
    profile, observations, report, shot = scene
    for index, frame, _ in observations:
        frame.driver_sample = _native_sample(index + 201)
    return profile, observations, report, shot


@pytest.mark.parametrize("curved", (False, True))
@pytest.mark.parametrize("fast", (False, True))
def test_preserves_baseline_and_original_provenance(curved, fast):
    scene = _native(_scene(curved, fast=fast))
    baseline = estimate_live_metric(*scene, native_media_foundation=True)
    result = review_native_subpixel_ball(*scene)
    hashes = tuple(sha256(frame.image).hexdigest() for _, frame, _ in scene[1])
    assert result.original_luma_sha256 == hashes
    assert result.frame_indexes == (8, 9)
    assert result.delivery_sequences == (209, 210)
    assert result.baseline_impact.x_mm == baseline["impact"]["x_mm"]
    assert result.baseline_impact.y_mm == baseline["impact"]["y_mm"]
    assert not result.sensor_contact_time_known
    assert not result.physically_validated
    assert estimate_live_metric(*scene, native_media_foundation=True) == baseline
    if fast:
        assert result.interpolated_impact is not None, result.withheld_reason
        assert abs(result.interpolated_impact.x_mm - result.baseline_impact.x_mm) > 2
    else:
        assert result.interpolated_impact is None
        assert "unique approaching contact crossing" in result.withheld_reason
    assert len(result.comparisons) == 2
    assert all(0 < fit.max_interpolated_pixel_shift_px <= 1.5 for fit in result.comparisons)
    assert all(fit.center_delta_mm > 0 for fit in result.comparisons)


def test_does_not_replace_alternate_radius_or_solve_after_native_gap():
    scene = _native_single_address_scene("valid")
    result = review_native_subpixel_ball(*scene)
    assert result.interpolated_impact is None
    assert "alternate address radius" in result.withheld_reason
    scene[1][-1][1].driver_sample = _native_sample(211)
    with pytest.raises(ValueError, match="consecutive Media Foundation"):
        review_native_subpixel_ball(*scene)


def test_missing_address_bridge_cannot_reach_subpixel_comparison():
    with pytest.raises(ValueError, match="continued native delivery"):
        review_native_subpixel_ball(*_native_single_address_scene("missing"))


def test_uncorroborated_native_originals_cannot_reach_subpixel_review():
    scene = _native(_scene(False, distortion="blur"))
    with pytest.raises(ValueError):
        review_native_subpixel_ball(*scene)
