import numpy as np
import pytest

from openflight.camera.stationary_multiview_ball_image import observe_stationary_ball_image


def _scene(*, contrast=120, motion=0, occluded=False):
    yy, xx = np.indices((120, 154))
    random = np.random.default_rng(42)
    frames = []
    for i in range(12):
        dx, dy = xx - 71.2 - (i // 4) * motion, yy - 61.6
        mix = np.clip((17.0 - np.hypot(dx, dy)) / 2.0 + .5, 0, 1)
        if occluded:
            mix[(dx < -5) & (dy < -4)] = 0
        y = 33 + contrast * mix + random.normal(0, 1.8, xx.shape)
        frames.append(np.uint8(np.clip(y, 0, 255)))
    return frames


def _run(frames):
    return observe_stationary_ball_image(frames, search_center_xy_px=(72, 62), radius_range_px=(14, 21))


@pytest.mark.parametrize("partial", [False, True])
def test_original_coordinates_and_partial_silhouette(partial):
    result = _run(_scene(occluded=partial))
    assert result.silhouette_center_px == pytest.approx((71.2, 61.6), abs=.25)
    assert result.apparent_diameter_px == pytest.approx(34.0, abs=.35)
    assert len(result.original_luma_sha256) == 12


@pytest.mark.parametrize(("contrast", "motion"), [(5, 0), (120, 1.6)])
def test_bad_original_evidence_abstains(contrast, motion):
    with pytest.raises(ValueError):
        _run(_scene(contrast=contrast, motion=motion))


def test_duplicate_luma_cannot_make_three_blocks():
    with pytest.raises(ValueError, match="Repeated"):
        _run([_scene()[0]] * 12)


def test_median_cannot_hide_a_returning_ball_in_all_blocks():
    frames = _scene()
    for i in (0, 4, 8):
        frames[i] = np.roll(frames[i], 4, axis=1)
    with pytest.raises(ValueError):
        _run(frames)
