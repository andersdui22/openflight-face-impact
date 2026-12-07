"""Diagnostic-only radial brightness transitions around a stationary image proposal.

A transition is not an observed ball rim. This module returns no edge pixels,
does not infer an occlusion mask, and never qualifies evidence for measurement.
"""

from dataclasses import dataclass
from hashlib import sha256
from itertools import islice
from math import ceil, isfinite

import numpy as np

_SECTORS = 24
_STEP_DEG = 360 / _SECTORS
_MAX_FRAMES = 8
_MIN_DROP_Y = 20.0


@dataclass(frozen=True)
class OpticalEdgeSector:
    """Sector diagnostics: positive means darker outward; observed means evaluable.

    Observed frames counts inputs with computable statistics, not rim samples.
    """

    angle_deg: float
    median_radius_px: float | None
    signed_drop_y: float | None
    radius_range_px: tuple[float, float] | None
    observed_frames: int
    state: str


@dataclass(frozen=True)
class OpticalEdgeSupportReview:
    """Screening results around a proposed radius, not optical/measured geometry."""

    frame_count: int
    sectors: tuple[OpticalEdgeSector, ...]
    angular_span_deg: float
    max_unknown_gap_deg: float
    radius_band_px: tuple[float, float]
    core_clipped_fraction: float
    edge_clipped_fraction: float
    status: str = "diagnostic_only"


@dataclass(frozen=True)
class _Transition:
    radius: float
    drop: float
    state: str


def _bounded_proposal(images, center_xy_px, radius_px, clip_level):
    frames = tuple(islice(iter(images), _MAX_FRAMES + 1))
    if not 1 <= len(frames) <= _MAX_FRAMES:
        raise ValueError("provide one to eight stationary native luminance frames")
    if type(clip_level) is not int or not 1 <= clip_level <= 255:
        raise ValueError("clip code must be an integer in the uint8 luminance range")
    center = tuple(center_xy_px)
    if len(center) != 2 or not all(type(v) in (int, float) and isfinite(v) for v in center):
        raise ValueError("provide a finite independent image-space center")
    if type(radius_px) not in (int, float) or not isfinite(radius_px) or not 8 <= radius_px <= 128:
        raise ValueError("independent radius must be between 8 and 128 pixels")
    shape = getattr(frames[0], "shape", ())
    if len(shape) != 2 or min(shape) < 1 or max(shape) > 4096:
        raise ValueError("original uint8 luminance must be a bounded 2D image")
    if any(
        not isinstance(frame, np.ndarray) or frame.shape != shape or frame.dtype != np.uint8
        for frame in frames
    ):
        raise ValueError("frames must be same-sized native uint8 luminance arrays")
    if not (0 <= center[0] < shape[1] and 0 <= center[1] < shape[0]):
        raise ValueError("independent center must be inside the image")
    extent = ceil(radius_px + max(4.0, 0.25 * radius_px) + 5.0)
    cx, cy = (round(value) for value in center)
    x0, y0, x1, y1 = cx - extent, cy - extent, cx + extent + 1, cy + extent + 1
    if not (0 <= x0 < x1 <= shape[1] and 0 <= y0 < y1 <= shape[0]):
        raise ValueError("optical support search region is clipped by the image boundary")
    crops = tuple(frame[y0:y1, x0:x1] for frame in frames)
    if len({sha256(crop.tobytes()).digest() for crop in crops}) != len(crops):
        raise ValueError("identical native luminance crops cannot corroborate stationary evidence")
    yy, xx = np.ogrid[y0:y1, x0:x1]
    return (
        crops,
        np.hypot(xx - center[0], yy - center[1]),
        np.mod(np.rad2deg(np.arctan2(yy - center[1], xx - center[0])), 360),
    )


def _bands(radial, radius):
    return (
        (radial >= radius - 1.8) & (radial < radius - 0.25),
        (radial > radius + 0.25) & (radial <= radius + 1.8),
        (radial >= radius - 3.5) & (radial < radius - 1.0),
        (radial > radius + 1.0) & (radial <= radius + 3.5),
    )


def _classify_one(values, radial, search_radii, radius_band, clip_level):
    candidates = []
    for radius in search_radii:
        bands = _bands(radial, radius)
        if any(np.count_nonzero(mask) < 2 for mask in bands):
            continue
        inner, outer, far_inner, far_outer = (float(np.median(values[mask])) for mask in bands)
        saturation = float(np.mean(values[bands[0] | bands[1]] >= clip_level))
        candidates.append((float(radius), inner - outer, far_inner - far_outer, saturation))
    if not candidates:
        return None

    # Compare magnitudes so an outward brightening is explicitly negative,
    # never silently represented as positive edge evidence.
    radius, drop, broad_drop, clipping = max(candidates, key=lambda row: abs(row[1]))
    positive = [
        row[0]
        for row in candidates
        if row[1] >= max(_MIN_DROP_Y, 0.75 * drop) and row[1] >= 0.63 * row[2]
    ]
    if clipping >= 0.25:
        state = "clipped"
    elif drop < _MIN_DROP_Y:
        near = values[(radial >= radius_band[0]) & (radial <= radius_band[1])]
        state = "unknown_dark_gap" if len(near) and np.percentile(near, 85) <= 4 else "weak"
    elif drop < 0.63 * broad_drop:
        state = "blurred"
    elif any(b - a >= 2.5 for a, b in zip(positive, positive[1:])):
        state = "competing"
    elif not radius_band[0] <= radius <= radius_band[1]:
        state = "outside_radius_band"
    else:
        state = "supported"
    return _Transition(radius, drop, state)


def _summarize_sector(angle, rows):
    available = [row for row in rows if row is not None]
    if not available:
        return OpticalEdgeSector(angle, None, None, None, 0, "unevaluable")
    values = tuple(row.radius for row in available)
    radius_range = min(values), max(values)
    observed = sum(row.state == "supported" for row in available)
    states = {row.state for row in available}
    if "competing" in states:
        state = "competing"
    elif "clipped" in states:
        state = "clipped"
    elif observed == len(rows) and radius_range[1] - radius_range[0] <= 1.5:
        state = "supported"
    elif len(states) == 1 and observed == 0:
        state = available[0].state
    else:
        state = "unstable"
    return OpticalEdgeSector(
        angle,
        float(np.median(values)),
        float(np.median([row.drop for row in available])),
        radius_range,
        len(available),
        state,
    )


def _longest_circular_gap(flags):
    best = current = 0
    for missing in flags + flags:
        current = current + 1 if missing else 0
        best = min(len(flags), max(best, current))
    return best * _STEP_DEG


def review_optical_edge_support(images, *, center_xy_px, radius_px, clip_level=250):
    """Report signed outward changes around an independent stationary ball proposal.

    Requires spatially aligned original luminance frames. Sector angles begin
    with the bin centered on right (+X) and increase clockwise toward +Y.
    Neither consistent changes nor darkness establish optical rim or occlusion.
    """
    crops, radial, theta = _bounded_proposal(images, center_xy_px, radius_px, clip_level)
    tolerance = max(1.5, 0.12 * radius_px)
    radius_band = radius_px - tolerance, radius_px + tolerance
    search = max(4.0, 0.25 * radius_px)
    half_steps = int(2 * search)
    search_radii = radius_px + np.arange(-half_steps, half_steps + 1) * 0.5
    # The broad inner/outer bands extend at most 3.5 pixels from any
    # searched radius. Their union is continuous at the 0.5 px search
    # step. A core highlight or a crop corner does not corroborate edges.
    used = (radial >= search_radii[0] - 3.5) & (radial <= search_radii[-1] + 3.5)
    fingerprints = {sha256(crop[used].tobytes()).digest() for crop in crops}
    if len(fingerprints) != len(crops):
        raise ValueError(
            "identical native luminance crops in the sampled edge bands cannot corroborate support"
        )
    sector_index = np.floor((theta + _STEP_DEG * 0.5) / _STEP_DEG).astype(int) % _SECTORS
    sectors = []
    for index in range(_SECTORS):
        selected = sector_index == index
        rows = [
            _classify_one(crop[selected], radial[selected], search_radii, radius_band, clip_level)
            for crop in crops
        ]
        sectors.append(_summarize_sector(index * _STEP_DEG, rows))
    overlap = _longest_circular_gap([s.state != "supported" for s in sectors])
    angular_span = max(0.0, 360.0 - overlap - _STEP_DEG)

    def clipped_fraction(mask):
        return float(np.mean([np.mean(crop[mask] >= clip_level) for crop in crops]))

    return OpticalEdgeSupportReview(
        len(crops),
        tuple(sectors),
        angular_span,
        _longest_circular_gap([s.state == "unknown_dark_gap" for s in sectors]),
        radius_band,
        clipped_fraction(radial <= radius_px * 0.65),
        clipped_fraction((radial >= radius_band[0]) & (radial <= radius_band[1])),
    )
