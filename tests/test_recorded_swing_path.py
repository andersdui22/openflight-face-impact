"""Known independent synthetic error budgets bound to original frame receipts."""

from dataclasses import replace
from hashlib import sha256

import numpy as np
import pytest
from test_contact_swing_path import REF

from openflight.camera.ground_replay_evidence import GroundFrameOrigin, GroundReplayPose
from openflight.camera.recorded_swing_path import ReplayPathBounds, review_replay_swing_path
from openflight.camera.rigid_frame import RigidFrameTransform


def _case(y=(-0., -7., -18., -25.)):
    origins = tuple(
        GroundFrameOrigin(
            "synthetic-replay", i + 10, i + 100, sha256(f"frame-{i}".encode()).hexdigest(),
            sha256(f"luma-{i}".encode()).hexdigest(), None,
        )
        for i in range(4)
    )
    poses = tuple(
        GroundReplayPose(origin, RigidFrameTransform(np.eye(3), np.array([x, side, height])))
        for origin, x, side, height in zip(origins, (0, 25, 55, 80), y, (30, 45, 50, 77), strict=True)
    )
    bound = ReplayPathBounds(
        pose_calibration_revision="generated-optics-and-club", reference_revision=REF.revision,
        original_frames=origins, face_origin_error_mm=(.1, .2, .15, .12),
    )
    return dict(reference=REF, original_window=origins, poses=poses, departure_sources=origins[1:3],
                pose_calibration_revision=bound.pose_calibration_revision, bounds=bound)


@pytest.mark.parametrize(("y", "direction"), [
    ((0, -7, -18, -25), "in_to_out"), ((0, 7, 18, 25), "out_to_in"),
    ((0, 0, 0, 0), "neutral"), ((0, 5, 0, 5), "inconclusive"),
])
def test_review_uses_observed_pose_origin_and_explicit_error_budgets(y, direction):
    result = review_replay_swing_path(**_case(y))
    assert result.classification == direction
    assert result.physically_validated is False


@pytest.mark.parametrize(("changes", "code"), [
    ({"bounds": None}, "missing_independent_replay_position_bounds"),
    ({"departure_sources": None}, "need_bound_observed_ball_departure"),
    ({"reference": None}, "need_calibrated_target_and_player_hand"),
    ({"pose_calibration_revision": "new-setup"}, "replay_position_bound_mismatch"),
])
def test_refuses_missing_or_changed_evidence(changes, code):
    result = review_replay_swing_path(**{**_case(), **changes})
    assert result.classification == "inconclusive" and result.reason == code


def test_repeated_luma_or_nonconsecutive_driver_cannot_supply_a_direction():
    for field in ("luminance_sha256", "delivery_sequence"):
        case = _case()
        a, b, c, d = case["original_window"]
        values = {field: getattr(a, field) if field == "luminance_sha256" else c.delivery_sequence + 1}
        case["original_window"] = (a, replace(b, **values), c, d)
        assert review_replay_swing_path(**case).classification == "inconclusive"


def test_replay_never_borrows_a_pose_or_an_error_bound_from_another_frame():
    for field in ("poses", "bounds", "departure_sources"):
        case = _case()
        a, b, c, d = case["original_window"]
        foreign = replace(b, recording_id="different-original")
        if field == "poses":
            poses = case[field]
            case[field] = (poses[0], replace(poses[1], origin=foreign), *poses[2:])
        elif field == "bounds":
            case[field] = replace(case[field], original_frames=(a, foreign, c, d))
        else:
            case[field] = (foreign, c)
        assert review_replay_swing_path(**case).classification == "inconclusive"


@pytest.mark.parametrize("errors", ((0, 0, 0, 0), (.1, True, .1, .1), (.1, .2, .1), (.1, float("inf"), .1, .1)))
def test_does_not_invent_error_from_pose_fit_or_allow_zero_placeholder(errors):
    case = _case()
    case["bounds"] = replace(case["bounds"], face_origin_error_mm=errors)
    result = review_replay_swing_path(**case)
    assert result.classification == "inconclusive"
    assert result.reason == "invalid_independent_replay_position_bounds"


def _recorded_case(departure):
    from io import BytesIO

    import cv2 as cv

    from openflight.camera.recorded_ground_window import read_ground_original_window

    mode = {"width": 320, "height": 240, "pixel_format": "NV12", "numerator": 210, "denominator": 1, "format": 2}
    raw = BytesIO()
    frames = []
    center_x = [110, 110, 110, 110, 142, 174, 206] if departure else [110, 110, 110, 110, None, None, None]
    for i, x in enumerate(center_x):
        image = np.full((240, 320), 30, dtype=np.uint8)
        image[0, 0] = i
        if x is not None:
            cv.circle(image, (x, 110), 16, 200, -1)  # pylint: disable=no-member
        payload = image.tobytes() + bytes([128]) * (image.size // 2)
        digest = sha256(payload).hexdigest()
        frames.append({"index": i, "offset": raw.tell(), "size": len(payload), "sha256": digest,
                       "driver_sample": {"delivery_sequence": i + 1, "discontinuity": False}})
        raw.write(payload)
    manifest = {"id": "synthetic-capture", "state": "complete", "mode": mode, "frames": frames}
    verified = read_ground_original_window(raw, manifest, 0, 6)[2:6]
    poses = tuple(
        GroundReplayPose(origin, RigidFrameTransform(np.eye(3), np.array([i*25., -i*7., 35.+i*8.])))
        for i, origin in enumerate(verified)
    )
    bounds = ReplayPathBounds("generated-club", REF.revision, verified, (.12,) * 4)
    return raw, manifest, dict(reference=REF, poses=poses, bounds=bounds,
                              pose_calibration_revision=bounds.pose_calibration_revision)


@pytest.mark.parametrize(("departure", "expected"), [(True, "in_to_out"), (False, "inconclusive")])
def test_recorded_review_reuses_verified_ball_departure_not_disappearance(departure, expected):
    from openflight.camera.recorded_swing_path import review_recorded_swing_path

    raw, manifest, inputs = _recorded_case(departure)
    result = review_recorded_swing_path(raw, manifest, (0, 6), **inputs)
    assert result.classification == expected and not result.physically_validated
    if departure:
        assert result.around_departure == (3, 4)
        raw.seek(0)
        raw.write(b"altered")
        with pytest.raises(ValueError, match="SHA-256"):
            review_recorded_swing_path(raw, manifest, (0, 6), **inputs)
    else:
        assert result.reason == "need_bound_observed_ball_departure"


def test_independent_target_angle_bound_can_withhold_same_original_motion():
    case = _case()
    case["reference"] = replace(REF, direction_error_deg=20.)
    result = review_replay_swing_path(**case)
    assert result.classification == "inconclusive"
    assert result.reason == "local_segments_disagree_or_overlap_neutral_zone"


@pytest.mark.parametrize(("threshold", "bracket", "confirmed", "expected"), [
    (140, [3, 4], 5, "in_to_out"),
    (254, [3, 4], 5, "inconclusive"),
    (140, [2, 3], 4, "inconclusive"),
    (140, [3, 4], 6, "inconclusive"),
    (None, [3, 4], 5, "inconclusive"),
    (True, [3, 4], 5, "inconclusive"),
])
def test_automatic_replay_only_corroborates_its_saved_detector_and_departure(
    threshold, bracket, confirmed, expected,
):
    from openflight.camera.recorded_swing_path import review_recorded_swing_path

    raw, manifest, inputs = _recorded_case(True)
    event = {
        "replay_departure_bracket_indexes": bracket,
        "replay_confirmation_frame_index": confirmed,
    }
    if threshold is not None:
        event["detection_settings"] = {
            "threshold": threshold, "minimum_area": 130, "marker_threshold": 210,
        }
    manifest.update(capture_purpose="automatic_shot_window", automatic_shot=event)
    result = review_recorded_swing_path(raw, manifest, (0, 6), **inputs)
    assert result.classification == expected
    assert result.physically_validated is False
    if expected == "inconclusive":
        assert result.reason == "need_bound_observed_ball_departure"


def test_imported_partial_automatic_receipt_cannot_be_used_as_manual_replay():
    from openflight.camera.recorded_swing_path import review_recorded_swing_path

    raw, manifest, inputs = _recorded_case(True)
    manifest["automatic_shot"] = {
        "replay_departure_bracket_indexes": [3, 4],
        "detection_settings": {"threshold": 140, "minimum_area": 130, "marker_threshold": 210},
    }
    result = review_recorded_swing_path(raw, manifest, (0, 6), **inputs)
    assert result.classification == "inconclusive"
    assert result.reason == "need_bound_observed_ball_departure"
