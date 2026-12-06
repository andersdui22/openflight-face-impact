"""Generated foreground proposals, never confirmed occlusion or physical data."""

import numpy as np
import pytest


def _scene():
    yy, xx = np.indices((210, 220))
    radius = 30.
    center = (104., 103.)
    rr = np.hypot(xx - center[0], yy - center[1])
    originals = tuple(np.where(rr < radius, level, 26).astype(np.uint8) for level in (157, 159, 161))
    return center, radius, rr, originals


def test_compact_raw_change_suggests_unconfirmed_foreground():
    from openflight.camera.native_partial_foreground import suggest_foreground_change

    center, radius, _, originals = _scene()
    target = originals[1].copy()
    target[87:126, 124:150] = 92
    result = suggest_foreground_change(target, originals, center, radius)
    assert result is not None
    assert result.xyxy == (124, 87, 150, 126)
    assert result.inside_changed_pixels > 0 and result.outside_changed_pixels > 0
    assert result.operator_confirmation_required is True
    assert result.physically_validated is False


@pytest.mark.parametrize("problem", ("dark_interior", "global_exposure", "shadow_too_weak", "two_candidates"))
def test_foreground_suggestion_abstains_instead_of_masking_unknown_darkness(problem):
    from openflight.camera.native_partial_foreground import suggest_foreground_change

    center, radius, distance, originals = _scene()
    target = originals[1].copy()
    if problem == "dark_interior":
        target[(distance < radius) & (np.indices(target.shape)[1] > 126)] = 26
    elif problem == "global_exposure":
        target = (target.astype(np.int16) + 35).astype(np.uint8)
    elif problem == "shadow_too_weak":
        target[87:126, 124:150] = 150
        target[distance > radius] = 26
    else:
        target[87:126, 124:150] = 92
        target[87:126, 57:84] = 92
    assert suggest_foreground_change(target, originals, center, radius) is None
