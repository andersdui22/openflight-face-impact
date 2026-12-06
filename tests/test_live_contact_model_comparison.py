"""Compare contact models using the same qualified original-image endpoints."""

from hashlib import sha256

import numpy as np
import pytest
from test_real_shot_live_metric import _native_sample, _scene

from openflight.camera.live_contact_model_comparison import compare_native_contact_models
from openflight.camera.real_shot_live_metric import estimate_live_metric

# pylint: disable=protected-access


def _native_scene(curved, distortion=None):
    profile, frames, report, shot = _scene(curved, distortion)
    for index, frame, _ in frames:
        frame.driver_sample = _native_sample(index + 201)
    return profile, frames, report, shot


@pytest.mark.parametrize("curved", (False, True))
def test_native_comparison_matches_live_chord_and_preserves_input_basis(curved):
    scene = _native_scene(curved)
    expected = estimate_live_metric(*scene, native_media_foundation=True)
    bracket, _ = scene[3]["departure_bracket_indexes"]
    review = compare_native_contact_models(*scene)
    observed = review.models.endpoint_chord.impact
    steady = review.models.stationary.impact
    assert observed is not None and steady is not None
    assert observed.x_mm == expected["impact"]["x_mm"]
    assert observed.y_mm == expected["impact"]["y_mm"]
    # The synthetic center starts left of the middle of the outgoing chord.
    assert observed.x_mm - steady.x_mm == pytest.approx(0.32 if curved else 0.57, abs=0.15)
    assert review.frame_indexes == (bracket, bracket + 1)
    assert review.delivery_sequences == (209, 210)
    assert review.original_luma_sha256 == tuple(
        sha256(frame.image.tobytes()).hexdigest() for _, frame, _ in scene[1]
    )
    assert review.models.physically_validated is False
    assert review.models.sensor_contact_time_known is False
    assert review.models.stationary_center_bound is None


@pytest.mark.parametrize("problem,reason", [
    ("gap", "consecutive"),
    ("discontinuity", "uninterrupted"),
    ("repeated", "directly localized"),
    ("missing_marker", "strong observed dots"),
    ("dark", "boundary|contrast|circular|radius|optical"),
])
def test_comparison_does_not_bypass_native_or_optical_gate(problem, reason):
    scene = _native_scene(False, "missing" if problem == "missing_marker" else None)
    frames = scene[1]
    second = frames[-1][1]
    if problem == "gap":
        second.driver_sample = _native_sample(211)
    elif problem == "discontinuity":
        second.driver_sample = _native_sample(210, discontinuity=True)
    elif problem == "repeated":
        frames[-1] = (9, second, True)
    elif problem == "dark":
        second.image = np.zeros_like(second.image)
    with pytest.raises(ValueError, match=reason):
        compare_native_contact_models(*scene)


def test_qualified_pixels_alone_do_not_guarantee_approaching_contact():
    review = compare_native_contact_models(*_native_scene(False, "no_crossing"))
    assert review.models.model_comparison == "both_models_withheld"
    for model in (review.models.endpoint_chord, review.models.stationary):
        assert model.impact is None
        assert "unique approaching" in model.reason
