"""Review subpixel ball-edge sensitivity without altering an accepted live result."""

from dataclasses import dataclass, field
from hashlib import sha256
from typing import Literal

import cv2 as cv
import numpy as np

from .real_shot_live_metric import (
    _fit_ball_center,
    _prepare_live_contact,
    solve_live_contact_bracket,
)
from .real_shot_metric import MetricImpact
from .subpixel_optical_rim import review_subpixel_optical_rim

# The live input preparation and solver are shared for a controlled comparison.
# pylint: disable=protected-access,no-member


@dataclass(frozen=True)
class BallRimComparison:
    """Compare two range solutions derived from the same original silhouette."""

    frame_index: int
    original_count: int
    max_interpolated_pixel_shift_px: float
    center_delta_mm: float


@dataclass(frozen=True)
class NativeSubpixelBallReview:
    """Separate baseline and software hypotheses with unchanged marker poses."""

    frame_indexes: tuple[int, int]
    delivery_sequences: tuple[int, int]
    original_luma_sha256: tuple[str, str]
    baseline_impact: MetricImpact
    interpolated_impact: MetricImpact | None
    comparisons: tuple[BallRimComparison, ...]
    withheld_reason: str | None
    sensor_contact_time_known: Literal[False] = field(init=False, default=False)
    physically_validated: Literal[False] = field(init=False, default=False)


def _track_rows(report, bracket):
    return {
        row["index"]: row["ball"] for row in report["frames"]
        if row["index"] in bracket and not row["duplicate"]
    }


def _refine_ball_endpoint(profile, raw, ball_track, radius, reference):
    baseline_pixels, baseline = reference
    alternate = review_subpixel_optical_rim(raw, ball_track, radius)
    if not np.array_equal(alternate.original_samples_xy_px, baseline_pixels):
        raise ValueError("Subpixel review could not reproduce the original accepted optical rim")
    pixels = alternate.interpolated_samples_xy_px
    fitted = _fit_ball_center(profile, pixels)
    shift = float(np.linalg.norm(pixels - baseline_pixels, axis=1).max())
    delta = float(np.linalg.norm(fitted.center_camera_mm - baseline))
    return fitted.center_camera_mm, shift, delta


def review_native_subpixel_ball(profile, observations, report, shot):
    """Interpolate only independently accepted native rims; keep the pose and bracket."""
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
    if prepared.address_frames:
        # A low-light alternative search radius must not silently be replaced.
        return NativeSubpixelBallReview(
            (before, after), (prepared.native_sequences[before], prepared.native_sequences[after]),
            (first, last), baseline, None, (), "The qualified rim used an alternate address radius",
        )
    positions, comparisons, alternative, reason = [], [], None, None
    tracks = _track_rows(report, prepared.bracket)
    try:
        for index, image, contract, rim in zip(
            prepared.bracket, prepared.images, prepared.geometries, prepared.rim_samples,
            strict=True,
        ):
            center, shift, delta = _refine_ball_endpoint(
                profile, image, tracks[index], shot["ball_lock_radius_px"], (rim, contract[1]),
            )
            positions.append((contract[0], center))
            comparisons.append(BallRimComparison(index, len(rim), shift, delta))
        alternative = solve_live_contact_bracket(profile, positions[0], positions[1])
        if alternative is None:
            reason = "The interpolated ball rims do not support contact within the original limits"
    except (cv.error, np.linalg.LinAlgError):
        reason = "Subpixel ball geometry could not be resolved"
    except ValueError as error:
        reason = str(error)
    return NativeSubpixelBallReview(
        (before, after), (prepared.native_sequences[before], prepared.native_sequences[after]),
        (first, last), baseline, alternative, tuple(comparisons), reason,
    )
