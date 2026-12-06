"""Compare two pose-path models without treating original order as sensor timing."""

from dataclasses import dataclass, field
from functools import partial
from hashlib import sha256
from typing import Literal

import cv2 as cv
import numpy as np

from .native_partial_contact_rim import _target_pose
from .real_shot_live_metric import (
    _native_delivery_sequence,
    _prepare_live_contact,
    _solve_live_contact_path,
    solve_live_contact_bracket,
)
from .real_shot_metric import ContactHypothesis, MetricImpact
from .rigid_frame import RigidFrameTransform

# pylint: disable=no-member,protected-access


@dataclass(frozen=True)
class ContactPosePathReview:
    """Conditional chord and local three-pose comparison, never a selected measurement."""

    baseline: MetricImpact | None
    baseline_reason: str | None
    three_pose: MetricImpact | None
    three_pose_reason: str | None
    physically_validated: Literal[False] = field(init=False, default=False)
    sensor_contact_time_known: Literal[False] = field(init=False, default=False)


def _local_vects(prior, before, after):
    rotations = tuple(cv.Rodrigues(before.rotation.T @ pose.rotation)[0].ravel()
                      for pose in (prior, after))
    if any(np.linalg.norm(vector) >= np.pi - .001 for vector in rotations):
        raise ValueError("The adjacent poses do not establish a unique local orientation")
    translations = np.stack([
        pose.translation_mm - before.translation_mm for pose in (prior, after)
    ])
    return np.stack(rotations), translations


def _quadratic(before, after, local, fractions):
    rotation_vectors, translations = local
    a = before.ball_center_camera_mm
    b = after.ball_center_camera_mm
    first = before.camera_from_face
    for fraction in fractions:
        weights = .5 * fraction * np.array([fraction - 1., fraction + 1.])
        step = weights @ rotation_vectors
        if np.linalg.norm(step) >= np.pi - .001:
            raise ValueError("The modeled path leaves the local orientation branch")
        rotation, _ = cv.Rodrigues(step)
        pose = RigidFrameTransform(
            first.rotation @ rotation, first.translation_mm + weights @ translations,
        )
        yield ContactHypothesis(pose, a + fraction * (b - a))


def _outcome(solve, *args):
    try:
        candidate = solve(*args)
    except ValueError as error:
        return None, str(error)
    return candidate, None if candidate is not None else "outline_or_phase_sensitivity"


def review_contact_pose_path(profile, prior_pose, before, after):
    """Compare pose interpolation using one additional independently bound pose.

    The three positions have phase coordinates -1, 0, 1 by source order,
    not exposure time. The two-contact-endpoint ball trajectory is unchanged
    for both hypotheses.
    """
    if not isinstance(prior_pose, RigidFrameTransform):
        raise ValueError("Supply the preceding independently fitted pose")
    if not all(isinstance(item, ContactHypothesis) for item in (before, after)):
        raise ValueError("Supply both calibrated endpoint hypotheses")
    endpoints = [(row.camera_from_face, row.ball_center_camera_mm) for row in (before, after)]
    baseline, reason = _outcome(solve_live_contact_bracket, profile, *endpoints)
    try:
        local = _local_vects(prior_pose, before.camera_from_face, after.camera_from_face)
    except ValueError as error:
        return ContactPosePathReview(baseline, reason, None, str(error))
    three_pose, comparison_reason = _outcome(
        _solve_live_contact_path, profile, partial(_quadratic, before, after, local),
    )
    return ContactPosePathReview(baseline, reason, three_pose, comparison_reason)


@dataclass(frozen=True)
class NativeContactPosePathReview:
    """Original-frame receipts accompanying the conditional hypotheses."""

    frame_indexes: tuple[int, int, int]
    delivery_sequences: tuple[int, int, int]
    original_luma_sha256: tuple[str, str, str]
    profile_revision: str
    comparison: ContactPosePathReview


def review_native_contact_pose_path(profile, observations, report, shot):
    """Use one independent original before the usual qualified departure endpoints."""
    observations = tuple(observations)
    prepared = _prepare_live_contact(
        profile, observations, report, shot, native_media_foundation=True,
    )
    before, after = prepared.bracket
    targets = [(frame, duplicate) for index, frame, duplicate in observations if index == before - 1]
    if len(targets) != 1 or targets[0][1]:
        raise ValueError("The previous pose needs an independent native original")
    frame = targets[0][0]
    prior_sequence = _native_delivery_sequence(frame)
    if prior_sequence + 1 != prepared.native_sequences[before]:
        raise ValueError("The prior pose and bracket must share consecutive native delivery")
    hashes = tuple(
        sha256(image.tobytes()).hexdigest() for image in (frame.image, *prepared.images)
    )
    if len(set(hashes)) != 3:
        raise ValueError("All three poses need independent original luminance")
    prior = _target_pose(profile, shot, before - 1)
    endpoints = [ContactHypothesis(*geometry) for geometry in prepared.geometries]
    review = review_contact_pose_path(profile, prior, *endpoints)
    return NativeContactPosePathReview(
        (before - 1, before, after),
        (prior_sequence, prepared.native_sequences[before], prepared.native_sequences[after]),
        hashes, profile.revision, review,
    )
