"""Optical rim sensitivity on already qualified automatic observations."""

from dataclasses import dataclass, field
from hashlib import sha256
from math import hypot
from typing import Literal

import cv2 as cv
import numpy as np

from .contact_pixel_sensitivity import radial_rim_scenarios, rim_quadrant_omissions
from .real_shot_live_metric import (
    _fit_ball_center,
    _prepare_live_contact,
    solve_live_contact_bracket,
)
from .real_shot_metric import MetricImpact

# pylint: disable=protected-access,no-member


@dataclass(frozen=True)
class RimStressSummary:
    """No synthetic scenario is a new image or a measurement uncertainty bound."""

    attempted: int
    supported: int
    largest_supported_shift_mm: float | None


@dataclass(frozen=True)
class NativeRimSizeReview:
    """Artificial scenario spread separated from evidence and physical accuracy."""

    frame_indexes: tuple[int, int]
    delivery_sequences: tuple[int, int]
    original_luma_sha256: tuple[str, str]
    baseline: MetricImpact
    attempted: int
    supported: int
    largest_supported_shift_mm: float | None
    sector_omissions: RimStressSummary
    physically_validated: Literal[False] = field(init=False, default=False)
    sensor_contact_time_known: Literal[False] = field(init=False, default=False)


def _collect_shifts(profile, prepared, baseline, scenarios):
    width, height = profile.calibration.image_size
    attempted, shifts = 0, []
    for index, samples in enumerate(prepared.rim_samples):
        for changed in scenarios(samples):
            attempted += 1
            if changed is None or any(not (0 <= x < width and 0 <= y < height) for x, y in changed):
                continue
            try:
                sphere = _fit_ball_center(profile, changed)
                trial = list(prepared.geometries)
                trial[index] = (trial[index][0], sphere.center_camera_mm)
                candidate = solve_live_contact_bracket(profile, trial[0], trial[1])
            except (ValueError, cv.error, np.linalg.LinAlgError):
                continue
            if candidate is not None:
                shifts.append(hypot(candidate.x_mm - baseline.x_mm, candidate.y_mm - baseline.y_mm))
    return RimStressSummary(attempted, len(shifts), max(shifts, default=None))


def review_native_rim_size(profile, observations, report, shot):
    """Compare one-endpoint rim-size and quadrant-omission scenarios.

    Both original native endpoints and the unperturbed contact must pass
    first; the experiment cannot complete missing rays or promote a candidate.
    """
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
    radial = _collect_shifts(profile, prepared, baseline, radial_rim_scenarios)
    omitted = _collect_shifts(profile, prepared, baseline, rim_quadrant_omissions)
    return NativeRimSizeReview(
        (before, after), (prepared.native_sequences[before], prepared.native_sequences[after]),
        (first, last), baseline, radial.attempted, radial.supported,
        radial.largest_supported_shift_mm, omitted,
    )
