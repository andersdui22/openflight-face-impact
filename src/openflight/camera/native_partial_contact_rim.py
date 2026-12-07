"""Review a visible partial rim using independently retained native address frames."""

from dataclasses import dataclass, field
from hashlib import sha256
from math import isfinite
from typing import Literal

import numpy as np

from .live_stationary_rim_review import (
    NativeStationaryAddressReview,
    _check_address_tracks,
    review_native_stationary_address,
)
from .native_partial_foreground import suggest_foreground_change
from .native_stationary_contact_review import _independent_address_centers
from .planar_face_occlusion_review import review_club_face_depth
from .planar_face_rim_review import PlanarFaceRimReview, review_club_face_partial_rim
from .real_shot_live_metric import (
    _fit_marker_pose,
    _native_contact_sequences,
    _strong_marker_inputs,
)
from .real_shot_live_metric_profile import LiveMetricProfile
from .real_shot_marker_profile import GEOMETRIC_REACQUISITION
from .rigid_frame import RigidFrameTransform

# pylint: disable=protected-access


@dataclass(frozen=True)
class NativePartialContactRim:
    """Conditional optical evidence, no replacement ball endpoint or impact."""

    target_frame_index: int
    target_luma_sha256: str
    target_delivery_sequence: int
    profile_revision: str
    address_frame_indexes: tuple[int, ...]
    address_luma_sha256: tuple[str, ...]
    address_center_spread_mm: float
    review: PlanarFaceRimReview
    sensor_contact_time_known: Literal[False] = field(init=False, default=False)
    physically_validated: Literal[False] = field(init=False, default=False)


def _distinct_endpoints(observations, bracket):
    frames = {}
    for index, frame, duplicate in observations:
        if index not in bracket:
            continue
        if duplicate or index in frames:
            raise ValueError("The departure bracket needs distinct original frames")
        frames[index] = frame
    if set(frames) != set(bracket):
        raise ValueError("The departure bracket needs both original frames")
    sequences = _native_contact_sequences(frames, bracket)
    hashes = {i: sha256(frame.image.tobytes()).hexdigest() for i, frame in frames.items()}
    if len(set(hashes.values())) != len(bracket):
        raise ValueError("The departure bracket has identical original luminance")
    return frames, sequences, hashes


def _target_pose(profile, shot, index):
    matches = [row for row in shot["local_clubhead"]["frames"] if row["index"] == index]
    if len(matches) != 1 or matches[0].get("candidate_policy") == GEOMETRIC_REACQUISITION:
        raise ValueError("The target needs independently tracked, bound marker observations")
    model, positions = _strong_marker_inputs(profile, matches[0])
    return _fit_marker_pose(profile, model, positions).camera_from_face


def _address_prior(profile, address, endpoint_hashes, limit):
    if set(endpoint_hashes).intersection(address.original_luma_sha256):
        raise ValueError("Address and departure originals share identical luminance")
    centers = _independent_address_centers(profile, address.rim, len(address.frame_indexes))
    spread = float(np.linalg.norm(centers[:, None] - centers, axis=-1).max())
    if not isfinite(spread) or spread > limit:
        raise ValueError("Independent address shapes disagree in depth")
    return np.median(centers, axis=0), spread


@dataclass(frozen=True)
class _NativePartialTarget:
    index: int
    image: np.ndarray
    sha256: str
    delivery_sequence: int
    address: NativeStationaryAddressReview
    sphere_prior_mm: np.ndarray
    spread_mm: float
    face_pose: RigidFrameTransform


def _prepare_target(  # pylint: disable=too-many-arguments,too-many-locals
    profile, observations, report, shot, *, target_frame_index, target_luma_sha256,
    max_address_center_spread_mm, allow_earlier_address=False,
):
    if not isinstance(profile, LiveMetricProfile):
        raise ValueError("Use a prepared camera and club calibration")
    if (not isinstance(max_address_center_spread_mm, (int, float))
            or isinstance(max_address_center_spread_mm, bool)
            or not isfinite(max_address_center_spread_mm) or max_address_center_spread_mm <= 0):
        raise ValueError("Provide a positive independent address-center agreement limit")
    before, after = bracket = tuple(shot["departure_bracket_indexes"])
    if (not isinstance(target_frame_index, int) or isinstance(target_frame_index, bool)
            or target_frame_index != before or after != before + 1):
        raise ValueError("Bind the foreground only to the last stationary departure frame")
    observations = tuple(observations)
    frames, sequences, hashes = _distinct_endpoints(observations, bracket)
    if hashes[before] != target_luma_sha256:
        raise ValueError("The reviewed foreground does not match the target original luminance")
    center = tuple(shot["ball_lock_px"])
    radius = shot["ball_lock_radius_px"]
    address = review_native_stationary_address(
        observations, report, shot, allow_earlier=allow_earlier_address,
    )
    _check_address_tracks(report, (before,), center, radius)
    prior, spread = _address_prior(profile, address, hashes.values(), max_address_center_spread_mm)
    pose = _target_pose(profile, shot, before)
    return _NativePartialTarget(
        before, frames[before].image, hashes[before], sequences[before],
        address, prior, spread, pose,
    )


def review_native_partial_contact_rim(  # pylint: disable=too-many-arguments
    profile, observations, report, shot, *, target_frame_index, target_luma_sha256,
    independently_observed_mask, max_address_center_spread_mm, depth_margin_mm,
    outline_margin_mm, allow_earlier_address=False,
):
    """Check only the last stationary candidate; no address transfer to a moving ball."""
    context = _prepare_target(
        profile, observations, report, shot, target_frame_index=target_frame_index,
        target_luma_sha256=target_luma_sha256,
        max_address_center_spread_mm=max_address_center_spread_mm,
        allow_earlier_address=allow_earlier_address,
    )
    address = context.address
    review = review_club_face_partial_rim(
        context.image, profile=profile, camera_from_face=context.face_pose,
        independent_ball_center_mm=context.sphere_prior_mm,
        center_xy_px=address.rim.fitted_center_xy_px, radius_px=address.rim.fitted_radius_px,
        independently_observed_mask=independently_observed_mask,
        thresholds=address.thresholds, clip_level=250,
        depth_margin_mm=depth_margin_mm, outline_margin_mm=outline_margin_mm,
    )
    return NativePartialContactRim(
        context.index, context.sha256, context.delivery_sequence, profile.revision,
        address.frame_indexes, address.original_luma_sha256, context.spread_mm, review,
    )


def suggest_native_partial_contact_foreground(  # pylint: disable=too-many-arguments
    profile, observations, report, shot, *, target_frame_index, target_luma_sha256,
    max_address_center_spread_mm, depth_margin_mm, outline_margin_mm, allow_earlier_address=False,
):
    """Suggest foreground for the operator to identify before requesting a review."""
    observations = tuple(observations)
    context = _prepare_target(
        profile, observations, report, shot, target_frame_index=target_frame_index,
        target_luma_sha256=target_luma_sha256,
        max_address_center_spread_mm=max_address_center_spread_mm,
        allow_earlier_address=allow_earlier_address,
    )
    address = context.address
    originals = {i: frame.image for i, frame, duplicate in observations
                 if not duplicate and i in address.frame_indexes}

    def qualify(changed_inner_pixels):
        depth = review_club_face_depth(
            profile, context.face_pose, context.sphere_prior_mm, changed_inner_pixels,
            depth_margin_mm=depth_margin_mm, outline_margin_mm=outline_margin_mm,
        )
        return depth.face_ahead_count >= max(6, .6 * len(changed_inner_pixels))

    return suggest_foreground_change(
        context.image, tuple(originals[index] for index in address.frame_indexes),
        address.rim.fitted_center_xy_px, address.rim.fitted_radius_px, qualify_inner_pixels=qualify,
    )
