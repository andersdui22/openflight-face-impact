"""Cross-check a stationary approach contact against independent native optical originals."""

from dataclasses import dataclass, field
from hashlib import sha256
from math import isfinite
from typing import Literal

import numpy as np

from .live_stationary_rim_review import review_native_stationary_address
from .real_shot_live_metric import (
    _fit_ball_center,
    _prepare_live_contact,
    solve_live_contact_bracket,
)
from .real_shot_metric import MetricImpact

# pylint: disable=protected-access


@dataclass(frozen=True)
class NativeStationaryContactReview:
    """Conditional hypotheses with distinct earlier and departure frame support."""

    held_static_impact: MetricImpact | None
    endpoint_chord_impact: MetricImpact | None
    address_frames: tuple[int, ...]
    address_original_luma_sha256: tuple[str, ...]
    address_center_spread_mm: float
    address_to_last_stationary_delta_mm: float
    withheld_reason: str | None
    sensor_contact_time_known: Literal[False] = field(init=False, default=False)
    physically_validated: Literal[False] = field(init=False, default=False)


def _independent_address_centers(profile, rim, count):
    by_frame = [{} for _ in range(count)]
    for sector in rim.support:
        for index, pixel in sector:
            by_frame[index][pixel] = None
    if any(len(row) < 20 for row in by_frame):
        raise ValueError("Each address original must independently support its own optical sphere")
    return np.array([
        _fit_ball_center(profile, tuple(row)).center_camera_mm for row in by_frame
    ])


def review_native_stationary_contact(profile, observations, report, shot, *, max_center_delta_mm):
    """Test a fixed ball prior while preserving all normal native endpoint requirements.

    The explicit limit bounds agreement in this engineering experiment only,
    not physical precision. Three independently fitted static depths must
    correspond to the last stationary endpoint and cannot replace its pixels.
    """
    if (
        not isinstance(max_center_delta_mm, (float, int)) or isinstance(max_center_delta_mm, bool)
        or not isfinite(max_center_delta_mm) or max_center_delta_mm <= 0
    ):
        raise ValueError("Provide a positive independent address-center agreement limit")
    prepared = _prepare_live_contact(
        profile, observations, report, shot, native_media_foundation=True,
    )
    address = review_native_stationary_address(observations, report, shot)
    departure_hashes = {sha256(image.tobytes()).hexdigest() for image in prepared.images}
    if departure_hashes.intersection(address.original_luma_sha256):
        raise ValueError("Address and departure originals share identical luminance")
    centers = _independent_address_centers(profile, address.rim, len(address.frame_indexes))
    spread = float(np.linalg.norm(centers[:, None] - centers, axis=-1).max())
    delta = float(np.linalg.norm(centers - prepared.geometries[0][1], axis=1).max())
    if max(spread, delta) > max_center_delta_mm:
        raise ValueError(
            "Independent address shapes and last stationary original disagree in depth"
        )
    prior = np.median(centers, axis=0)
    chord = solve_live_contact_bracket(profile, *prepared.geometries)
    left, right = (geometry[0] for geometry in prepared.geometries)
    try:
        held = solve_live_contact_bracket(profile, (left, prior), (right, prior))
        reason = None if held else "Outline or contact-phase sensitivity withheld the model"
    except ValueError as error:
        held, reason = None, str(error)
    return NativeStationaryContactReview(
        held, chord, address.frame_indexes, address.original_luma_sha256, spread, delta, reason,
    )
