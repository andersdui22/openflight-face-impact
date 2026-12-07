"""Raw known-lobe reprojection comparison without substituting a production pose."""

from hashlib import sha256
from math import hypot

import numpy as np
import pytest
from test_real_shot_live_metric import _native_sample, _scene

from openflight.camera.live_subpixel_pose_review import review_native_subpixel_pose
from openflight.camera.real_shot_live_metric import estimate_live_metric

# pylint: disable=protected-access


def _scene_with_fractional_lobes(curved, *, fast=True, seed_quantization=0.25):
    scene = _scene(curved, fast=fast)
    for index, frame, _ in scene[1]:
        frame.driver_sample = _native_sample(index + 201)
    for (_, frame, _), marker_view in zip(scene[1], scene[3]["local_clubhead"]["frames"], strict=True):
        image = frame.image.astype(float)
        # Re-render only the independent synthetic dots, preserving the raw sphere.
        image[image == 245] = 26
        for index, (x, y) in enumerate(marker_view["positions_px"]):
            if not marker_view["observed"][index]:
                continue
            cx, cy = round(x), round(y)
            yy, xx = np.mgrid[cy - 4:cy + 5, cx - 4:cx + 5]
            image[cy - 4:cy + 5, cx - 4:cx + 5] += (
                172 * np.exp(-0.5 * ((xx - x)**2 + (yy - y)**2) / 1.15**2)
            )
            marker_view["positions_px"][index] = [x + seed_quantization * (cx - x), y + seed_quantization * (cy - y)]
        frame.image = np.clip(np.rint(image), 0, 255).astype(np.uint8)
    return scene


def test_preserves_baseline_and_compares_independent_subpixel_pose_fit():
    scene = _scene_with_fractional_lobes(False)
    baseline = estimate_live_metric(*scene, native_media_foundation=True)
    review = review_native_subpixel_pose(*scene)
    assert review.baseline_impact.x_mm == baseline["impact"]["x_mm"]
    assert review.baseline_impact.y_mm == baseline["impact"]["y_mm"]
    assert review.refined_impact is not None
    assert review.refined_impact.physically_validated is False
    assert review.sensor_contact_time_known is False
    assert review.frame_indexes == (8, 9)
    assert review.delivery_sequences == (209, 210)
    assert review.original_luma_sha256 == tuple(
        sha256(frame.image.tobytes()).hexdigest() for _, frame, _ in scene[1]
    )
    expected = estimate_live_metric(*_scene(False, fast=True))["impact"]
    x, y = expected["x_mm"], expected["y_mm"]
    baseline_shift = hypot(review.baseline_impact.x_mm - x, review.baseline_impact.y_mm - y)
    refined_shift = hypot(review.refined_impact.x_mm - x, review.refined_impact.y_mm - y)
    assert refined_shift < 0.04 < baseline_shift
    for comparison in review.pose_fits:
        assert comparison.refined_rms_px < comparison.baseline_rms_px
        assert comparison.max_marker_shift_px <= .75


def test_curved_scene_with_mixed_ball_and_marker_pixels_withholds_only_alternate():
    scene = _scene_with_fractional_lobes(True)
    baseline = estimate_live_metric(*scene, native_media_foundation=True)
    review = review_native_subpixel_pose(*scene)
    # This fixture has a lobe embedded in the bright, partially overwritten
    # ball raster. A low residual on just the selected pixels does not make
    # the lobe an independent observation.
    assert review.refined_impact is None
    assert review.withheld_reason == (
        "Not every strong observed marker supports an independent subpixel fit"
    )
    assert review.baseline_impact.x_mm == baseline["impact"]["x_mm"]
    assert review.baseline_impact.y_mm == baseline["impact"]["y_mm"]
    assert review.sensor_contact_time_known is False
    assert review.physically_validated is False


def test_withholds_the_alternate_pose_when_one_observed_dot_has_no_independent_lobe():
    scene = _scene_with_fractional_lobes(False)
    x, y = map(round, scene[3]["local_clubhead"]["frames"][1]["positions_px"][0])
    scene[1][1][1].image[y - 3:y + 4, x - 3:x + 4] = 26
    review = review_native_subpixel_pose(*scene)
    assert review.baseline_impact is not None
    assert review.refined_impact is None
    assert "subpixel" in review.withheld_reason.lower()


def test_never_uses_refinement_to_rescue_an_unsupported_production_crossing():
    scene = _scene_with_fractional_lobes(False, fast=False, seed_quantization=1.0)
    with pytest.raises(ValueError, match="unique approaching"):
        review_native_subpixel_pose(*scene)


def test_gap_is_not_replaced_by_a_subpixel_fit():
    scene = _scene_with_fractional_lobes(False)
    scene[1][1][1].driver_sample = _native_sample(211)
    with pytest.raises(ValueError, match="consecutive"):
        review_native_subpixel_pose(*scene)


def test_only_independently_supported_unsaturated_wings_enable_an_alternative():
    scene = _scene_with_fractional_lobes(False)
    unchanged = review_native_subpixel_pose(*scene, allow_clipped_wings=True)
    assert unchanged.refined_impact is None
    assert "No independently supported clipped lobe" in unchanged.withheld_reason

    truth = _scene(False, fast=True)
    x, y = truth[3]["local_clubhead"]["frames"][0]["positions_px"][0]
    u, v = round(x), round(y)
    yy, xx = np.mgrid[v-4:v+5, u-4:u+5]
    image = scene[1][0][1].image
    altered = 26 + 360 * np.exp(-.5 * ((xx-x)**2 + (yy-y)**2) / 1.15**2)
    image[v-4:v+5, u-4:u+5] = np.clip(np.rint(altered), 0, 255).astype(np.uint8)
    standard = review_native_subpixel_pose(*scene)
    additional = review_native_subpixel_pose(*scene, allow_clipped_wings=True)
    assert standard.baseline_impact == additional.baseline_impact
    assert standard.refined_impact is None and additional.refined_impact is not None
    assert [row.clipped_lobes_supported for row in additional.pose_fits] == [1, 0]
    expected = estimate_live_metric(*truth)["impact"]
    x_mm, y_mm = additional.refined_impact.x_mm, additional.refined_impact.y_mm
    assert hypot(x_mm - expected["x_mm"], y_mm - expected["y_mm"]) < .04
    assert not additional.physically_validated and not additional.sensor_contact_time_known

    image[v-4:v+5, u-4:u-1] = 26
    damaged = review_native_subpixel_pose(*scene, allow_clipped_wings=True)
    assert damaged.baseline_impact == standard.baseline_impact
    assert damaged.refined_impact is None
