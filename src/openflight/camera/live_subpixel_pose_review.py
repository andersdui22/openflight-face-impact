"""Evaluate same-label raw subpixel poses alongside the unchanged live estimate."""

from dataclasses import dataclass, field
from hashlib import sha256
from math import dist
from typing import Literal

import cv2 as cv
import numpy as np

from .real_shot_live_metric import (
    _fit_marker_pose,
    _prepare_live_contact,
    _strong_marker_inputs,
    solve_live_contact_bracket,
)
from .real_shot_metric import MetricImpact
from .subpixel_marker import refine_observed_marker

# pylint: disable=protected-access,no-member


@dataclass(frozen=True)
class MarkerPoseComparison:
    """Fit residuals on the same strong marker observations, not accuracy."""

    frame_index: int
    count: int
    baseline_rms_px: float
    refined_rms_px: float
    max_marker_shift_px: float
    clipped_lobes_supported: int = 0


@dataclass(frozen=True)
class NativeSubpixelPoseReview:
    """Conditional sensitivity check, not a new selected or validated estimate."""

    frame_indexes: tuple[int, int]
    delivery_sequences: tuple[int, int]
    original_luma_sha256: tuple[str, str]
    baseline_impact: MetricImpact
    refined_impact: MetricImpact | None
    pose_fits: tuple[MarkerPoseComparison, ...]
    withheld_reason: str | None
    sensor_contact_time_known: Literal[False] = field(init=False, default=False)
    physically_validated: Literal[False] = field(init=False, default=False)


def _refine_pose(profile, image, markers, *, allow_clipped_wings=False):
    model, seeds = _strong_marker_inputs(profile, markers)
    refined, clipped_count = [], 0
    for seed in seeds:
        point = refine_observed_marker(image, seed)
        if point is None and allow_clipped_wings:
            point = refine_observed_marker(image, seed, allow_censored_core=True)
            clipped_count += point is not None
        if point is None:
            raise ValueError(
                "Not every strong observed marker supports an independent subpixel fit"
            )
        refined.append(point)
    if len(set(refined)) != len(seeds) or any(
        dist(point, seed) >= dist(point, other)
        for index, (point, seed) in enumerate(zip(refined, seeds, strict=True))
        for other_index, other in enumerate(seeds)
        if index != other_index
    ):
        raise ValueError("Subpixel refinement would change or merge an existing correspondence")
    pose = _fit_marker_pose(profile, model, refined)
    max_shift = max(dist(point, seed) for point, seed in zip(refined, seeds, strict=True))
    return pose, max_shift, clipped_count


def review_native_subpixel_pose(profile, observations, report, shot, *, allow_clipped_wings=False):
    """Refine only the already-qualified marker lobe, with the original optical ball."""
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
    candidate, fits, reason = None, [], None
    refined = []
    try:
        for index, image, markers, geometry, fit in zip(
            prepared.bracket, prepared.images, prepared.marker_views,
            prepared.geometries, prepared.fits, strict=True,
        ):
            pose, shift, count = _refine_pose(
                profile, image, markers, allow_clipped_wings=allow_clipped_wings,
            )
            refined.append((pose.camera_from_face, geometry[1]))
            fits.append(MarkerPoseComparison(
                index, fit["strong_observed_dots"], fit["pose_rms_px"], pose.rms_px, shift, count,
            ))
        if allow_clipped_wings and not any(row.clipped_lobes_supported for row in fits):
            raise ValueError("No independently supported clipped lobe occurred in this pair")
        candidate = solve_live_contact_bracket(profile, refined[0], refined[1])
        if candidate is None:
            reason = "The refined subpixel poses did not support impact within the original limits"
    except (ValueError, cv.error, np.linalg.LinAlgError) as error:
        reason = (
            str(error) if isinstance(error, ValueError)
            else "Subpixel pose geometry could not be resolved"
        )
    return NativeSubpixelPoseReview(
        (before, after), (prepared.native_sequences[before], prepared.native_sequences[after]),
        (first, last), baseline, candidate, tuple(fits), reason,
    )
