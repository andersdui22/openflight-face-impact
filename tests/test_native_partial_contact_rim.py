"""Generated independent address, original observation mask and calibrated face."""

from hashlib import sha256
from types import SimpleNamespace

import cv2 as cv
import numpy as np
import pytest
from test_planar_face_rim_review import _scene
from test_real_shot_live_metric import _native_sample

# pylint: disable=no-member


def _case(curved=False):
    image, inputs = _scene(curved)
    profile = inputs["profile"]
    pose = inputs["camera_from_face"]
    mask = inputs["independently_observed_mask"]
    optics = profile.calibration
    dots = cv.projectPoints(
        pose.apply(np.asarray(profile.marker_xyz_mm)),
        np.zeros(3), np.zeros(3), optics.camera_matrix, optics.distortion,
    )[0].reshape(-1, 2).tolist()
    count = len(dots)
    original = image.copy()
    yy, xx = np.indices(image.shape)
    cx, cy = map(float, inputs["center_xy_px"])
    dx = (yy - cy) * optics.camera_matrix[0, 0] / optics.camera_matrix[1, 1]
    disk = np.hypot(xx - cx, dx) <= inputs["radius_px"]
    frames = [np.where(disk, 165 + i, 28).astype(np.uint8) for i in range(3)]
    frames.append(original)
    frames.append(np.roll(np.where(disk, 166, 28).astype(np.uint8), 38, axis=1))
    records = [
        (idx, SimpleNamespace(image=frame, driver_sample=_native_sample(idx + 200)), False)
        for idx, frame in enumerate(frames, 5)
    ]
    ball = {"x": cx, "y": cy, "radius": inputs["radius_px"]}
    report = {"frames": [
        {"index": i, "duplicate": False, "ball_source": "configured", "ball": ball.copy()}
        for i in range(5, 9)
    ]}
    shot = {
        "departure_bracket_indexes": [8, 9], "lock_frame_index": 5,
        "ball_lock_px": [cx, cy], "ball_lock_radius_px": inputs["radius_px"],
        "local_clubhead": {"frames": [{
            "index": 8, "observed": [True] * count, "marker_evidence": ["observed"] * count,
            "positions_px": dots, "candidate_policy": "club_profile",
        }]},
    }
    target_sha = sha256(original.tobytes()).hexdigest()
    options = dict(
        target_frame_index=8, target_luma_sha256=target_sha,
        independently_observed_mask=mask,
        max_address_center_spread_mm=4., depth_margin_mm=2., outline_margin_mm=.5,
    )
    return (profile, records, report, shot), options


@pytest.mark.parametrize("curved", (False, True))
def test_native_partial_rim_binds_earlier_sphere_and_current_visible_pixels(curved):
    from openflight.camera.native_partial_contact_rim import review_native_partial_contact_rim

    inputs, options = _case(curved)
    result = review_native_partial_contact_rim(*inputs, **options)
    assert result.address_frame_indexes == (5, 6, 7)
    assert result.target_frame_index == 8
    assert result.target_luma_sha256 == options["target_luma_sha256"]
    assert result.target_delivery_sequence == 208
    assert result.address_center_spread_mm < 4.
    assert result.review.candidate.angular_span_deg >= 210.
    assert all(not options["independently_observed_mask"][y, x]
               for x, y in result.review.candidate.samples_xy_px)
    assert result.sensor_contact_time_known is result.physically_validated is False


@pytest.mark.parametrize(("problem", "reason"), [
    ("moving_index", "last stationary"),
    ("hash", "does not match"),
    ("delivery_gap", "consecutive"),
    ("duplicate_departure", "identical original luminance"),
    ("duplicate_address", "share identical luminance"),
    ("weak_marker_pose", "four distinct strong"),
    ("reacquired_marker_pose", "independently tracked"),
    ("nonstationary_track", "stationary tracker lock"),
    ("no_observed_mask", "known-occlusion"),
])
def test_native_partial_rim_withholds_unbound_or_nonindependent_evidence(problem, reason):
    from openflight.camera.native_partial_contact_rim import review_native_partial_contact_rim
    from openflight.camera.real_shot_marker_profile import GEOMETRIC_REACQUISITION

    inputs, options = _case()
    _, records, report, shot = inputs
    if problem == "moving_index":
        options["target_frame_index"] = 9
    elif problem == "hash":
        options["target_luma_sha256"] = "0" * 64
    elif problem == "delivery_gap":
        records[-1][1].driver_sample = _native_sample(220)
    elif problem == "duplicate_departure":
        records[-1][1].image = records[-2][1].image.copy()
    elif problem == "duplicate_address":
        records[-1][1].image = records[0][1].image.copy()
    elif problem == "weak_marker_pose":
        shot["local_clubhead"]["frames"][0]["marker_evidence"][0] = "weak_observed"
    elif problem == "reacquired_marker_pose":
        shot["local_clubhead"]["frames"][0]["candidate_policy"] = GEOMETRIC_REACQUISITION
    elif problem == "nonstationary_track":
        report["frames"][-1]["ball"]["x"] += 8
    elif problem == "no_observed_mask":
        options["independently_observed_mask"][:] = False
    with pytest.raises(ValueError, match=reason):
        review_native_partial_contact_rim(*inputs, **options)


def test_foreground_box_is_withheld_when_depth_order_disagrees_with_raster_change():
    from openflight.camera.native_partial_contact_rim import (
        suggest_native_partial_contact_foreground,
    )

    inputs, options = _case()
    profile, records, _, shot = inputs
    frame = records[-2][1]
    frame.image = records[0][1].image.copy()
    frame.image[225:255, 336:358] = 92
    options.pop("independently_observed_mask")
    options["target_luma_sha256"] = sha256(frame.image.tobytes()).hexdigest()
    assert suggest_native_partial_contact_foreground(*inputs, **options) is not None
    optics = profile.calibration
    dots_behind = cv.projectPoints(
        np.asarray(profile.marker_xyz_mm, dtype=float), np.array([3.10, .09, .05]),
        np.array([18., 0., 700.]), optics.camera_matrix, optics.distortion,
    )[0].reshape(-1, 2).tolist()
    shot["local_clubhead"]["frames"][0]["positions_px"] = dots_behind
    assert suggest_native_partial_contact_foreground(*inputs, **options) is None
