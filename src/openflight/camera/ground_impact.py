"""Experimental ground geometry from qualified metric poses, not camera events.

The estimate uses the sampled-vertex chord. A conflicting shortest-rotation
alternative can withhold it. Neither model detects actual surface contact or
reconstructs exposure timing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

from .rigid_frame import RigidFrameTransform

_EPS_MM = 1e-8
_EPS_FRACTION = 1e-10
_MIN_RELATIVE_ROTATION_COSINE = np.cos(np.deg2rad(30))
Relation = Literal["before_ball", "at_ball", "after_ball"]
Status = Literal["estimated", "sampled", "no_crossing_in_model", "withheld"]


@dataclass(frozen=True)
class GroundReference:
    """Independent plane, target direction, ball center and comparison band, all in one frame.

    The normal must point away from the ground. The forward vector is projected
    onto the plane, as is the center of the stationary ball.
    """

    plane_origin_mm: np.ndarray
    outward_normal: np.ndarray
    target_forward: np.ndarray
    stationary_ball_center_mm: np.ndarray
    near_ball_mm: float


@dataclass(frozen=True)
class SolePoseSample:
    """An ordered source frame; None denotes a missing or unqualified pose."""

    frame_index: int
    ground_from_club: RigidFrameTransform | None


@dataclass(frozen=True)
class GroundObservation:
    """An outcome for one model quantity, or a reason for withholding it."""

    status: Status
    reason: str | None = None
    ball_relative_mm: float | None = None
    relation: Relation | None = None
    frame_bracket: tuple[int, int] | None = None
    fraction: float | None = None
    sample_frame: int | None = None
    clearance_mm: float | None = None


@dataclass(frozen=True)
class GroundClearanceSample:
    """Range of equally low sole vertices at a single supported model pose."""

    frame_index: int
    clearance_mm: float
    ball_relative_min_mm: float
    ball_relative_max_mm: float


@dataclass(frozen=True)
class GroundAnalysis:
    """Separate contact crossing, sampled low-point and per-frame model samples."""

    first_contact: GroundObservation
    low_point: GroundObservation
    clearance_samples: tuple[GroundClearanceSample, ...] = ()


def _vector(value: np.ndarray) -> np.ndarray:
    value = np.asarray(value, dtype=np.float64)
    if value.shape != (3,) or not np.isfinite(value).all():
        raise ValueError("ground reference must use finite XYZ triples")
    return value


def _basis(reference: GroundReference) -> tuple[np.ndarray, np.ndarray]:
    normal = _vector(reference.outward_normal)
    norm = np.linalg.norm(normal)
    if not np.isfinite(norm) or norm <= 1e-12:
        raise ValueError("ground normal must be nonzero")
    normal = normal / norm
    forward = _vector(reference.target_forward)
    forward = forward - (forward @ normal) * normal
    norm = np.linalg.norm(forward)
    if not np.isfinite(norm) or norm <= 1e-12:
        raise ValueError("target direction must have a ground-plane component")
    return normal, forward / norm


def _withheld(reason: str) -> GroundObservation:
    return GroundObservation("withheld", reason)


def _relation(offset: float, band: float) -> Relation:
    if offset < -band - _EPS_MM:
        return "before_ball"
    if offset > band + _EPS_MM:
        return "after_ball"
    return "at_ball"


def _representative(offsets: np.ndarray) -> float | None:
    if np.ptp(offsets) > _EPS_MM:
        return None
    return float(np.mean(offsets))


def _rotating_interval_dips(left, right, vertices, clearances, normal):
    """Test interior extrema of the shortest-rotation, linear-translation alternative."""
    before, after = clearances
    clear = (before > 0) & (after > 0)
    if not clear.any():
        return False
    relative = left.rotation.T @ right.rotation
    skew = np.asarray([
        relative[2, 1] - relative[1, 2],
        relative[0, 2] - relative[2, 0],
        relative[1, 0] - relative[0, 1],
    ]) * .5
    sine = np.linalg.norm(skew)
    if sine <= 1e-10:
        return False
    angle = np.arctan2(sine, (np.trace(relative) - 1.) * .5)
    axis = skew / sine
    candidates = vertices[clear]
    local_normal = left.rotation.T @ normal
    radial = candidates - (candidates @ axis)[:, None] * axis
    cosine_amplitude = radial @ local_normal
    sine_amplitude = np.cross(axis, radial) @ local_normal
    translation = (right.translation_mm - left.translation_mm) @ normal
    speed_amplitude = angle * np.hypot(cosine_amplitude, sine_amplitude)
    interior = (speed_amplitude > 0) & (np.abs(translation) <= speed_amplitude)
    if not interior.any():
        return False
    c, d = cosine_amplitude[interior], sine_amplitude[interior]
    initial = before[clear][interior]
    # dz/df = translation + angle * (-c sin(angle f) + d cos(angle f)).
    phase = np.arctan2(-c, d)
    delta = np.arccos(np.clip(-translation / speed_amplitude[interior], -1, 1))
    for root in (phase + delta, phase - delta):
        turn = np.mod(root, 2 * np.pi)
        valid = (turn > 0) & (turn < angle)
        heights = (
            initial + translation * (turn / angle) + c * (np.cos(turn) - 1.) + d * np.sin(turn)
        )
        if np.any(valid & (heights <= _EPS_MM)):
            return True
    return False


def _rotation_issues(poses, vertices, clearance, normal, rotation_cosines):
    for i, cosine in enumerate(rotation_cosines):
        if cosine < _MIN_RELATIVE_ROTATION_COSINE:
            yield "sole_rotation_too_large_for_chord_model"
        elif _rotating_interval_dips(poses[i], poses[i + 1], vertices, clearance[i:i + 2], normal):
            yield "rotating_sole_path_crosses_between_clear_samples"
        else:
            yield None


def _first_contact(
    clearance: np.ndarray,
    offsets: np.ndarray,
    frames: list[int],
    rotation_issues,
    band: float,
) -> GroundObservation:
    if min(clearance[0]) <= 0:
        return _withheld("initial_sole_not_above_ground")
    for left, (before, after, issue) in enumerate(zip(
        clearance[:-1], clearance[1:], rotation_issues, strict=True,
    )):
        if issue is not None:
            return _withheld(issue)
        vertex_ids = np.flatnonzero((before > 0) & (after <= 0))
        if vertex_ids.size == 0:
            continue
        fractions = before[vertex_ids] / (before[vertex_ids] - after[vertex_ids])
        first = float(min(fractions))
        coincident = vertex_ids[np.abs(fractions - first) <= _EPS_FRACTION]
        longitudinal = offsets[left, coincident] + first * (
            offsets[left + 1, coincident] - offsets[left, coincident]
        )
        offset = _representative(longitudinal)
        if offset is None:
            return _withheld("ambiguous_first_contact_offset")
        return GroundObservation(
            "estimated",
            ball_relative_mm=offset,
            relation=_relation(offset, band),
            frame_bracket=(frames[left], frames[left + 1]),
            fraction=first,
            clearance_mm=0.0,
        )
    return GroundObservation("no_crossing_in_model")


def _low_point(
    clearance: np.ndarray, offsets: np.ndarray, frames: list[int], band: float
) -> GroundObservation:
    height = clearance.min(axis=1)
    minima = np.flatnonzero(np.abs(height - height.min()) <= _EPS_MM)
    if minima[0] == 0 or minima[-1] == len(frames) - 1:
        return _withheld("lowest_sample_not_bracketed")
    if len(minima) != 1:
        return _withheld("ambiguous_lowest_sample")
    index = int(minima[0])
    low = float(height[index])
    offset = _representative(offsets[index, np.abs(clearance[index] - low) <= _EPS_MM])
    if offset is None:
        return _withheld("ambiguous_lowest_offset")
    return GroundObservation(
        "sampled",
        ball_relative_mm=offset,
        relation=_relation(offset, band),
        frame_bracket=(frames[index - 1], frames[index + 1]),
        sample_frame=frames[index],
        clearance_mm=low,
    )


def _clearance_samples(clearance, offsets, frames):
    results = []
    for frame, heights, distances in zip(frames, clearance, offsets, strict=True):
        low = float(heights.min())
        equally_low = distances[np.abs(heights - low) <= _EPS_MM]
        results.append(GroundClearanceSample(
            frame, low, float(equally_low.min()), float(equally_low.max()),
        ))
    return tuple(results)


def analyze_ground_and_low_point(
    reference: GroundReference | None,
    sole_vertices_mm: np.ndarray | None,
    samples: tuple[SolePoseSample, ...],
) -> GroundAnalysis:
    """Compare qualified contiguous poses without extrapolating or inventing observations.

    The caller must independently qualify the plane, sole geometry and metric
    poses in a shared coordinate frame. Never pass guessed poses for missing
    frames. Negative clearance represents modeled penetration, not instrumented
    contact. A no-crossing result only applies to this sampled model/window.
    """
    if reference is None or sole_vertices_mm is None:
        unknown = _withheld("missing_metric_plane_ball_or_sole")
        return GroundAnalysis(unknown, unknown)
    if len(samples) < 2:
        unknown = _withheld("missing_pose_bracket")
        return GroundAnalysis(unknown, unknown)
    frames = [sample.frame_index for sample in samples]
    if any(not isinstance(index, int) or isinstance(index, bool) or index < 0 for index in frames):
        raise ValueError("frame indices must be nonnegative integers")
    if any(right != left + 1 for left, right in zip(frames, frames[1:])):
        unknown = _withheld("noncontiguous_pose_evidence")
        return GroundAnalysis(unknown, unknown)
    if any(sample.ground_from_club is None for sample in samples):
        unknown = _withheld("missing_or_unqualified_pose")
        return GroundAnalysis(unknown, unknown)

    normal, forward = _basis(reference)
    origin = _vector(reference.plane_origin_mm)
    ball = _vector(reference.stationary_ball_center_mm)
    if (ball - origin) @ normal < -_EPS_MM:
        raise ValueError("stationary ball center is below the calibrated ground plane")
    band = float(reference.near_ball_mm)
    if not np.isfinite(band) or band < 0:
        raise ValueError("near-ball band must be finite and nonnegative")

    poses = [sample.ground_from_club for sample in samples if sample.ground_from_club is not None]
    vertices = np.stack([pose.apply(sole_vertices_mm) for pose in poses])
    rotations = np.stack([pose.rotation for pose in poses])
    rotation_cosines = (np.einsum("ijk,ijk->i", rotations[:-1], rotations[1:]) - 1) / 2
    clearance = (vertices - origin) @ normal
    offsets = (vertices - ball) @ forward
    if not np.isfinite(clearance).all() or not np.isfinite(offsets).all():
        raise ValueError("transformed ground geometry must be finite")
    clearance[np.abs(clearance) <= _EPS_MM] = 0.0
    return GroundAnalysis(
        _first_contact(
            clearance, offsets, frames,
            _rotation_issues(
                poses, np.asarray(sole_vertices_mm), clearance, normal, rotation_cosines,
            ),
            band,
        ),
        _low_point(clearance, offsets, frames, band),
        _clearance_samples(clearance, offsets, frames),
    )
