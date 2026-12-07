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


@pytest.mark.parametrize("case", ("valid", "pair_fallback"))
def test_reuses_exact_qualified_radius_in_subpixel_review_and_never_crosses_native_gap(case, monkeypatch):
    from openflight.camera import live_subpixel_ball_review as review
    from openflight.camera.real_shot_live_metric import _prepare_live_contact

    scene = _native_single_address_scene(case)
    radius = _prepare_live_contact(*scene, native_media_foundation=True).search_radius_px
    assert radius != pytest.approx(scene[3]["ball_lock_radius_px"])
    observed_radii = []
    original = review.review_subpixel_optical_rim

    def observe_radius(image, track, search_radius):
        observed_radii.append(search_radius)
        return original(image, track, search_radius)

    monkeypatch.setattr(review, "review_subpixel_optical_rim", observe_radius)
    baseline = estimate_live_metric(*scene, native_media_foundation=True)
    result = review_native_subpixel_ball(*scene)
    assert len(result.comparisons) == 2, result.withheld_reason
    assert observed_radii == [radius, radius]
    assert result.baseline_impact.x_mm == baseline["impact"]["x_mm"]
    assert estimate_live_metric(*scene, native_media_foundation=True) == baseline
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


def test_replay_compares_sampling_density_of_the_same_qualified_originals():
    data = _native(_scene(False, fast=True))
    baseline = estimate_live_metric(*data, native_media_foundation=True)
    review = review_native_subpixel_ball(*data)
    assert review.sampling_density_withheld_reason is None
    assert tuple(row.frame_index for row in review.sampling_density) == (8, 9)
    assert tuple(row.original_count for row in review.sampling_density) == tuple(
        row.original_count for row in review.comparisons
    )
    assert all(0 <= row.density_balanced_max_residual_rad <= .003
               and row.center_delta_mm > 0 for row in review.sampling_density)
    assert estimate_live_metric(*data, native_media_foundation=True) == baseline
