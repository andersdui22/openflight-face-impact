"""Measure how much independent marker disagreement affects a native contact."""

from dataclasses import dataclass, field
from hashlib import sha256
from math import acos, degrees
from typing import Literal

import cv2 as cv
import numpy as np

from .real_shot_live_metric import (
    _POSE_REPROJECTION_LIMIT_PX,
    _fit_marker_pose,
    _prepare_live_contact,
    _strong_marker_indexes,
    _strong_marker_inputs,
    solve_live_contact_bracket,
)
from .real_shot_metric import MetricImpact

# pylint: disable=protected-access,no-member


@dataclass(frozen=True)
class HeldOutMarkerCase:
    """Conditional leave-one-observed-dot-out result, not a removable bad-dot vote."""

    frame_index: int
    marker_id: str
    held_out_residual_px: float | None
    pose_origin_shift_mm: float | None
    pose_rotation_shift_deg: float | None
    alternative_impact: MetricImpact | None
    withheld_reason: str | None


@dataclass(frozen=True)
class NativeMarkerHoldoutReview:
    """Only finite original inputs; never substitute a four-dot result automatically."""

    frame_indexes: tuple[int, int]
    delivery_sequences: tuple[int, int]
    original_luma_sha256: tuple[str, str]
    baseline: MetricImpact
    cases: tuple[HeldOutMarkerCase, ...]
    endpoints_without_independent_holdout: tuple[int, ...]
    sensor_contact_time_known: Literal[False] = field(init=False, default=False)
    physically_validated: Literal[False] = field(init=False, default=False)


def _check_alternate(profile, original, model, observed):
    angle = float((np.trace(original.rotation.T @ model.rotation) - 1.) / 2.)
    rotation_shift = degrees(acos(min(1., max(-1., angle))))
    shift = float(np.linalg.norm(original.translation_mm - model.translation_mm))
    center = model.apply(observed[0][None, :])
    if center[0, 2] <= 0:
        raise ValueError("Held-out dot lies behind the camera")
    zeros = np.zeros(3)
    predicted = cv.projectPoints(
        center, zeros, zeros, profile.calibration.camera_matrix, profile.calibration.distortion,
    )[0].reshape(2)
    return float(np.linalg.norm(predicted - observed[1])), shift, rotation_shift


def _case(profile, prepared, side, marker_inputs, held):
    model, pixels, markers = marker_inputs
    index = prepared.bracket[side]
    label = profile.marker_ids[markers[held]]
    endpoints = list(prepared.geometries)
    original, same_ball = endpoints[side]
    keep = [i for i in range(len(model)) if i != held]
    residual = shift = rotation = impact = reason = None
    try:
        alternative = _fit_marker_pose(profile, model[keep], pixels[keep]).camera_from_face
        residual, shift, rotation = _check_alternate(
            profile, original, alternative, (model[held], pixels[held]),
        )
        if residual > _POSE_REPROJECTION_LIMIT_PX:
            reason = "Held-out dot disagrees with the pose at the existing reprojection limit"
        else:
            endpoints[side] = (alternative, same_ball)
            impact = solve_live_contact_bracket(profile, endpoints[0], endpoints[1])
            if impact is None:
                reason = "The held-out fit misses the existing outline or sensitivity limits"
    except (cv.error, np.linalg.LinAlgError):
        reason = "The held-out pose could not be calculated"
    except ValueError as error:
        reason = str(error)
    return HeldOutMarkerCase(index, label, residual, shift, rotation, impact, reason)


def review_native_marker_holdout(profile, observations, report, shot):
    """Independently predict each held-out dot and keep the original optical ball."""
    prepared = _prepare_live_contact(
        profile, observations, report, shot, native_media_foundation=True,
    )
    before, after = prepared.bracket
    first, last = (sha256(image.tobytes()).hexdigest() for image in prepared.images)
    if first == last:
        raise ValueError("Both original departure luma images must be distinct")
    baseline = solve_live_contact_bracket(profile, *prepared.geometries)
    if baseline is None:
        raise ValueError("The estimated contact leaves the outline or sensitivity limits")
    cases, unchecked = [], []
    for side, row in enumerate(prepared.marker_views):
        indexes = _strong_marker_indexes(profile, row)
        if len(indexes) < 5:
            unchecked.append(prepared.bracket[side])
            continue
        model, pixels = _strong_marker_inputs(profile, row)
        bundle = np.asarray(model), np.asarray(pixels), indexes
        cases.extend(_case(profile, prepared, side, bundle, held) for held in range(len(indexes)))
    return NativeMarkerHoldoutReview(
        (before, after), (prepared.native_sequences[before], prepared.native_sequences[after]),
        (first, last), baseline, tuple(cases), tuple(unchecked),
    )
