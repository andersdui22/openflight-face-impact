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


def _local_vects(before, neighbors, neighbor):
    rotations = np.stack([
        cv.Rodrigues(before.rotation.T @ pose.rotation)[0].ravel() for pose in neighbors
    ])
    half_angles = 0.5 * np.linalg.norm(rotations, axis=1)
    if np.any(2. * half_angles >= np.pi - .001):
        raise ValueError("The adjacent poses do not establish a unique local orientation")
    if neighbor == "following":
        # The positive-scalar quaternion lift represents the two principal
        # logs in the before-pose chart. A negative dot means their shortest
        # connecting rotation leaves that chart, even if both nodes are inside.
        vectors = 0.5 * rotations * np.sinc(half_angles[:, None] / np.pi)
        cover_dot = np.prod(np.cos(half_angles)) + vectors[0] @ vectors[1]
        if cover_dot <= np.cos(0.5 * (np.pi - .001)):
            raise ValueError("The following poses do not share a single local orientation branch")
    translations = np.stack([pose.translation_mm - before.translation_mm for pose in neighbors])
    return rotations, translations

def _quadratic(before, after, local, neighbor, fractions):
    rotation_vectors, translations = local
    a = before.ball_center_camera_mm
    b = after.ball_center_camera_mm
    first = before.camera_from_face
    for fraction in fractions:
        if neighbor == "following":
            # Nodes 0, 1, 2 with pose 0 as the local reference.
            weights = fraction * np.array([2. - fraction, .5 * (fraction - 1.)])
        else:
            # Nodes -1, 0, 1 with the same pose 0 as the local reference.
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


def review_contact_pose_path(profile, neighbor_pose, before, after, *, neighbor="prior"):
    """Compare pose interpolation using one additional independently bound pose.

    Local phase nodes are -1, 0, 1 or 0, 1, 2 by source order, not
    exposure time. The same two endpoint ball observations are used.
    """
    if neighbor not in ("prior", "following") or not isinstance(neighbor_pose, RigidFrameTransform):
        raise ValueError("Supply the preceding or following independently fitted pose")
    if not all(isinstance(item, ContactHypothesis) for item in (before, after)):
        raise ValueError("Supply both calibrated endpoint hypotheses")
    endpoints = [(row.camera_from_face, row.ball_center_camera_mm) for row in (before, after)]
    baseline, reason = _outcome(solve_live_contact_bracket, profile, *endpoints)
    last = after.camera_from_face
    neighbors = (last, neighbor_pose) if neighbor == "following" else (neighbor_pose, last)
    try:
        local = _local_vects(before.camera_from_face, neighbors, neighbor)
    except ValueError as error:
        return ContactPosePathReview(baseline, reason, None, str(error))
    three_pose, comparison_reason = _outcome(
        _solve_live_contact_path, profile, partial(_quadratic, before, after, local, neighbor),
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


def review_native_contact_pose_path(profile, observations, report, shot, *, neighbor="prior"):
    """Use one independent original beside the usual qualified departure endpoints."""
    if neighbor not in ("prior", "following"):
        raise ValueError("Choose the preceding or following original club pose")
    observations = tuple(observations)
    prepared = _prepare_live_contact(
        profile, observations, report, shot, native_media_foundation=True,
    )
    before, after = prepared.bracket
    following = neighbor == "following"
    target = after + 1 if following else before - 1
    matches = [(frame, duplicate) for index, frame, duplicate in observations if index == target]
    if len(matches) != 1 or matches[0][1]:
        raise ValueError("The neighboring pose needs an independent native original")
    frame = matches[0][0]
    sequence = _native_delivery_sequence(frame)
    indexes = (before, after, target) if following else (target, before, after)
    all_sequences = {**prepared.native_sequences, target: sequence}
    sequences = tuple(all_sequences[index] for index in indexes)
    if sequences != tuple(range(sequences[0], sequences[0] + 3)):
        raise ValueError("The neighboring pose and bracket must share consecutive native delivery")
    images = (*prepared.images, frame.image) if following else (frame.image, *prepared.images)
    hashes = tuple(sha256(image.tobytes()).hexdigest() for image in images)
    if len(set(hashes)) != 3:
        raise ValueError("All three poses need independent original luminance")
    pose = _target_pose(profile, shot, target)
    endpoints = [ContactHypothesis(*geometry) for geometry in prepared.geometries]
    review = review_contact_pose_path(profile, pose, *endpoints, neighbor=neighbor)
    return NativeContactPosePathReview(indexes, sequences, hashes, profile.revision, review)
