"""Review unlabeled observations along a calibrated, independently anchored pose chord."""

from dataclasses import dataclass, field
from itertools import combinations, product
from typing import Literal

import cv2 as cv
import numpy as np

from .partial_native_pose_review import _verified_frames, review_partial_native_pose
from .real_shot_contact_geometry import _interpolated_rigid
from .real_shot_live_metric import _fit_marker_pose, _strong_marker_inputs
from .real_shot_live_metric_profile import canonical_face_coordinates
from .real_shot_pose_3d import _front_visible

# pylint: disable=protected-access,no-member

_SAMPLES = 101
_MAX_ERROR_PX = 1.5
_ALTERNATE_MARGIN_PX = .75


@dataclass(frozen=True)
class PerspectiveMarkerReview:
    """Observed pixel candidates with conditional associations, not calibrated identities."""

    frame_indexes: tuple[int, int, int]
    delivery_sequences: tuple[int, int, int]
    original_luma_sha256: tuple[str, str, str]
    conditional_marker_ids: tuple[str, ...]
    observed_pixels_px: tuple[tuple[float, float], ...]
    phase_sample_span: tuple[float, float]
    independent_holdout_errors_px: tuple[float, float, float]
    physically_validated: Literal[False] = field(init=False, default=False)
    sensor_contact_time_known: Literal[False] = field(init=False, default=False)


def _candidate_pixels(candidates, size):
    pixels = np.asarray(candidates)
    shape_and_count = pixels.ndim == 2 and pixels.shape[1] == 2 and 3 <= len(pixels) <= 8
    if not shape_and_count or pixels.dtype.kind not in "iuf":
        raise ValueError("Provide three to eight distinct original strong candidate pixels")
    bounded = np.isfinite(pixels).all() and np.all(pixels >= 0) and np.all(pixels < size)
    if not bounded or len(np.unique(pixels, axis=0)) != len(pixels):
        raise ValueError("Provide three to eight distinct original strong candidate pixels")
    return pixels


def _path_distances(profile, poses, measured):
    model = canonical_face_coordinates(profile.marker_xyz_mm, profile.face_handedness)
    xyz = np.stack([pose.apply(model) for _, pose in poses])
    valid = np.array([_front_visible(pose, model) for _, pose in poses])
    zeros = np.zeros(3)
    predicted = cv.projectPoints(
        xyz.reshape(-1, 3), zeros, zeros, profile.calibration.camera_matrix,
        profile.calibration.distortion,
    )[0].reshape(len(poses), len(model), 2)
    distances = np.linalg.norm(predicted[:, :, None] - measured[None, None, :], axis=3)
    distances[~valid] = np.inf
    return distances


def _ordered_matches(distances):
    for frame in distances:
        order = np.argsort(frame, axis=1, kind="stable")[:, :2]
        eligible = np.flatnonzero(frame[np.arange(len(order)), order[:, 0]] <= _MAX_ERROR_PX)
        if len(eligible) != 3:
            yield None
            continue
        closest = order[eligible, 0]
        if len(np.unique(closest)) != 3 or np.any(
            frame[eligible, order[eligible, 1]] - frame[eligible, closest] < _ALTERNATE_MARGIN_PX
        ):
            yield None
            continue
        yield tuple(zip(map(int, eligible), map(int, closest), strict=True))


def _competing_phase(frame, selected):
    # A rejected four/five-dot or ambiguous phase can still accommodate a
    # different three-dot explanation. Count only injective associations;
    # treating the same blob as several dots would create a false veto.
    eligible = frame <= _MAX_ERROR_PX
    for slots in combinations(np.flatnonzero(eligible.any(axis=1)), 3):
        for blobs in product(*(np.flatnonzero(eligible[slot]) for slot in slots)):
            if len(set(blobs)) == 3 and tuple(zip(slots, blobs, strict=True)) != selected:
                return True
    return False


def _verified_matches(distances):
    supported = {index: match for index, match in enumerate(_ordered_matches(distances)) if match}
    if not supported or len(set(supported.values())) != 1:
        raise ValueError("No unique association of three original candidates along the pose path")
    start, stop = min(supported), max(supported)
    if start == 0 or stop == len(distances) - 1 or stop - start + 1 != len(supported):
        raise ValueError("The original candidates do not support a single interior pose phase")
    selected = supported[start]
    if any(_competing_phase(frame, selected)
           for index, frame in enumerate(distances) if index not in supported):
        raise ValueError("A competing three-dot association remains along the pose path")
    return selected


def review_unlabelled_middle_markers(profile, observations, endpoint_views, candidates):
    """Report only three actually measured pixels, and cross-check each held-out dot."""
    if len(endpoint_views) != 2 or len(observations) != 3:
        raise ValueError(
            "Provide adjacent native originals and two independent endpoint marker views"
        )
    views = (endpoint_views[0], {"index": observations[1][0]}, endpoint_views[1])
    _verified_frames(observations, views, profile.calibration.image_size)
    pixels = _candidate_pixels(candidates, profile.calibration.image_size)
    try:
        first, last = (
            _fit_marker_pose(profile, *_strong_marker_inputs(profile, view)).camera_from_face
            for view in endpoint_views
        )
        poses = tuple(_interpolated_rigid(first, last, np.linspace(0, 1, _SAMPLES)))
        assignments = _verified_matches(_path_distances(profile, poses, pixels))
    except (cv.error, np.linalg.LinAlgError) as error:
        raise ValueError("Could not check the calibrated marker projection") from error

    associated = dict(assignments)
    middle_view = {
        "index": observations[1][0],
        "positions_px": [pixels[associated[slot]].tolist() if slot in associated else None
                         for slot in range(len(profile.marker_ids))],
        "observed": [slot in associated for slot in range(len(profile.marker_ids))],
        "marker_evidence": ["observed" if slot in associated else "missing"
                           for slot in range(len(profile.marker_ids))],
    }
    checked = review_partial_native_pose(
        profile, observations, (endpoint_views[0], middle_view, endpoint_views[1]),
    )
    return PerspectiveMarkerReview(
        checked.frame_indexes, checked.delivery_sequences, checked.original_luma_sha256,
        checked.observed_middle_ids,
        tuple(tuple(map(float, pixels[index])) for _, index in assignments),
        checked.phase_sample_span, checked.leave_one_out_errors_px,
    )
