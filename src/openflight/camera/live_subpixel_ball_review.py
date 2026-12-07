"""Review subpixel ball-edge sensitivity without altering an accepted live result."""

from dataclasses import dataclass, field
from hashlib import sha256
from typing import Literal

import cv2 as cv
import numpy as np

from .ball_silhouette_density import compare_ball_sampling_density
from .calibrated_rays import calibrated_pixel_rays
from .real_shot_live_metric import (
    _BALL_SPHERE_RESIDUAL_LIMIT_RAD,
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
class SamplingDensityEvidence:
    """Compare two models on identical native pixels, not measured 3D deltas."""

    frame_index: int
    original_count: int
    center_delta_mm: float
    equal_ray_max_residual_rad: float
    density_balanced_max_residual_rad: float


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
    sampling_density: tuple[SamplingDensityEvidence, ...]
    sampling_density_withheld_reason: str | None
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


def _sampling_density(profile, prepared):
    results = []
    try:
        for index, pixels, (_, center) in zip(
            prepared.bracket, prepared.rim_samples, prepared.geometries, strict=True,
        ):
            rays = calibrated_pixel_rays(
                profile.calibration, pixels, image_size=profile.calibration.image_size,
            )
            comparison = compare_ball_sampling_density(
                rays, radius_mm=profile.ball_radius_mm,
                max_residual_rad=_BALL_SPHERE_RESIDUAL_LIMIT_RAD,
            )
            if not np.array_equal(comparison.baseline.center_camera_mm, center):
                raise ValueError("Sampling-density model did not reproduce the original sphere")
            results.append(SamplingDensityEvidence(
                index, len(rays), comparison.center_delta_mm,
                comparison.baseline.max_residual_rad, comparison.balanced.max_residual_rad,
            ))
    except (ValueError, np.linalg.LinAlgError, cv.error) as error:
        return (), str(error) if isinstance(error, ValueError) else (
            "Sampling-density geometry could not be resolved"
        )
    return tuple(results), None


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
    positions, comparisons, alternative, reason = [], [], None, None
    tracks = _track_rows(report, prepared.bracket)
    try:
        for index, image, contract, rim in zip(
            prepared.bracket, prepared.images, prepared.geometries, prepared.rim_samples,
            strict=True,
        ):
            center, shift, delta = _refine_ball_endpoint(
                profile, image, tracks[index], prepared.search_radius_px, (rim, contract[1]),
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
    density, density_reason = _sampling_density(profile, prepared)
    return NativeSubpixelBallReview(
        (before, after), (prepared.native_sequences[before], prepared.native_sequences[after]),
        (first, last), baseline, alternative, tuple(comparisons), reason, density, density_reason,
    )
