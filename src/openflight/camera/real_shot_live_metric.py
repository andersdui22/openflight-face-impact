"""Conditional contact estimate from two original live frames and prepared geometry."""

from dataclasses import asdict, dataclass, replace
from functools import partial

import cv2 as cv
import numpy as np

from .real_shot_contact_geometry import _interpolate
from .real_shot_live_metric_profile import canonical_face_coordinates
from .real_shot_live_optical import _rim_search, live_optical_rim
from .real_shot_marker_profile import GEOMETRIC_REACQUISITION
from .real_shot_metric import _curved_point, _radii, estimate_face_impact
from .real_shot_pose_3d import estimate_bound_ball_position, solve_bound_landmark_pose

# pylint: disable=protected-access,no-member

# A software sensitivity band, not accuracy or a calibrated uncertainty distribution.
_TANGENCY_BAND_MM = 0.5
_POSE_REPROJECTION_LIMIT_PX = 1.5
_BALL_SPHERE_RESIDUAL_LIMIT_RAD = .003


def _gap(hypothesis, radii, ball_radius):
    pose = hypothesis.camera_from_face
    center = pose.inverse().apply(hypothesis.ball_center_camera_mm[None, :])[0]
    if center[2] <= 0:
        raise ValueError("The optical ball center must be in front of the striking face")
    if radii is None:
        return float(center[2] - ball_radius)
    nearest = _curved_point(center, radii)
    if nearest is None:
        raise ValueError("The ball is outside the usable measured curvature")
    point, normal = nearest
    offset = center - point
    if np.dot(offset, normal) <= 0:
        raise ValueError("The ball is not on the outward side of the measured surface")
    return float(np.linalg.norm(offset) - ball_radius)


def _phase_for_gap(path, radii, ball_radius, target):
    lower, upper = 0.0, 1.0
    for _ in range(24):
        phase = (lower + upper) / 2
        hypothesis = next(path([phase]))
        if _gap(hypothesis, radii, ball_radius) > target:
            lower = phase
        else:
            upper = phase
    return (lower + upper) / 2


def solve_live_contact_bracket(profile, left, right):
    """Estimate only a supported approach crossing, never a measured exposure time."""
    return _solve_live_contact_path(profile, partial(_interpolate, left, right))


def _solve_live_contact_path(profile, path):
    """Reuse the same crossing, outline and phase-sensitivity gates for an explicit path."""
    outline = canonical_face_coordinates(profile.outline_xy_mm, profile.face_handedness)
    radii = _radii(profile.face, outline)
    ball_radius = profile.ball_radius_mm
    gaps = [
        _gap(hypothesis, radii, ball_radius)
        for hypothesis in path(np.linspace(0, 1, 13))
    ]
    if (
        gaps[0] <= _TANGENCY_BAND_MM
        or gaps[-1] >= -_TANGENCY_BAND_MM
        or any(b >= a for a, b in zip(gaps, gaps[1:]))
    ):
        raise ValueError("The two frames do not support a unique approaching contact crossing")
    nominal_phase, early_phase, late_phase = [
        _phase_for_gap(path, radii, ball_radius, gap)
        for gap in (0.0, _TANGENCY_BAND_MM, -_TANGENCY_BAND_MM)
    ]
    # A rotating or curved path can leave the outline between the endpoints
    # of the tangency band; even a straight path can pass nearer the origin.
    # Include interior phase samples, not imaginary frames or a continuous bound.
    band_phases = np.linspace(early_phase, late_phase, 9)
    alternatives = list(path([
        phase for phase in band_phases if abs(phase - nominal_phase) > 1e-10
    ]))
    nominal = next(path([nominal_phase]))
    outcome = estimate_face_impact(
        profile.face,
        outline,
        ball_radius,
        nominal,
        alternatives,
        tangency_tolerance_mm=0.51,
        max_spread_mm=2.0,
    )
    if outcome is not None and profile.face_handedness == "right":
        outcome = replace(
            outcome, x_mm=-outcome.x_mm,
            x_bounds_mm=(-outcome.x_bounds_mm[1], -outcome.x_bounds_mm[0]),
        )
    return outcome


def _strong_marker_indexes(profile, matched):
    evidence = matched.get("marker_evidence", [])
    observed = matched.get("observed", [])
    tracked = matched.get("positions_px", [])
    n = len(profile.marker_ids)
    if len(evidence) != n or len(observed) != n or len(tracked) != n:
        raise ValueError("No compatible live marker correspondence")
    return [i for i in range(n) if observed[i] is True and evidence[i] == "observed"]


def _strong_marker_inputs(profile, matched):
    indexes = _strong_marker_indexes(profile, matched)
    if len(indexes) < 4:
        raise ValueError("At least four distinct strong observed dots are needed at each endpoint")
    model = canonical_face_coordinates(
        [profile.marker_xyz_mm[i] for i in indexes], profile.face_handedness,
    )
    return model, [matched["positions_px"][i] for i in indexes]


def _fit_marker_pose(profile, model, positions):
    return solve_bound_landmark_pose(
        profile.calibration, model, positions,
        image_size=profile.calibration.image_size,
        max_rms_px=_POSE_REPROJECTION_LIMIT_PX,
        min_margin_px=0.1,
    )


def _fit_ball_center(profile, samples):
    return estimate_bound_ball_position(
        profile.calibration,
        samples,
        image_size=profile.calibration.image_size,
        radius_mm=profile.ball_radius_mm,
        max_residual_rad=_BALL_SPHERE_RESIDUAL_LIMIT_RAD,
    )


def _endpoint(profile, image, ball, stationary_radius, matched):
    model, positions = _strong_marker_inputs(profile, matched)
    pose = _fit_marker_pose(profile, model, positions)
    rim = live_optical_rim(image, ball, stationary_radius)
    sphere = _fit_ball_center(profile, rim.samples_xy_px)
    fit = {
        "strong_observed_dots": len(positions),
        "pose_method": pose.method,
        "pose_rms_px": pose.rms_px,
        "optical_rim_samples": len(rim.samples_xy_px),
        "optical_rim_threshold_shift_px": rim.max_threshold_shift_px,
        "sphere_max_residual_rad": sphere.max_residual_rad,
    }
    return (pose.camera_from_face, sphere.center_camera_mm), fit, rim.samples_xy_px


def _address_rim(images, tracks, lock, bracket, radius):
    image = images.get(lock)
    address = tracks.get(lock)
    if (
        image is None
        or address is None
        or any(np.array_equal(image, images[index]) for index in bracket)
    ):
        raise ValueError("Low-light localization needs a distinct independent raw address image")
    stable = tracks[bracket[0]]
    displacement = np.hypot(
        address["ball"]["x"] - stable["ball"]["x"],
        address["ball"]["y"] - stable["ball"]["y"],
    )
    if not displacement <= max(2.0, radius * 0.35):
        raise ValueError(
            "Low-light localization does not match the independently locked address ball"
        )
    return live_optical_rim(image, address["ball"], radius)


def _independent_address_pair(images, tracks, bracket, radius):
    """Corroborate radius with two adjacent stationary originals, not endpoint substitutes."""
    before, after = bracket
    stable = tracks[before]["ball"]
    previous = None
    for index in range(before - 1, max(-1, before - 6), -1):
        image, track = images.get(index), tracks.get(index)
        if image is None or track is None:
            break
        ball = track["ball"]
        if (
            np.hypot(ball["x"] - stable["x"], ball["y"] - stable["y"])
            > max(1.0, min(3.0, radius * 0.15))
            or not 0.85 <= ball["radius"] / radius <= 1.15
            or np.array_equal(image, images[before]) or np.array_equal(image, images[after])
        ):
            break
        try:
            rim = live_optical_rim(image, ball, radius)
            # Compare the same camera-space window, not background elsewhere.
            _, _, _, (x0, y0, x1, y1), _, _ = _rim_search(image, stable, radius)
            crop = image[y0:y1, x0:x1]
        except ValueError:
            previous = None
            continue
        if previous is not None:
            later_index, later, later_crop = previous
            distinct = not np.array_equal(crop, later_crop)
            if (
                distinct
                and np.linalg.norm(
                    np.subtract(rim.fitted_center_xy_px, later.fitted_center_xy_px)
                ) <= 1
                and abs(rim.fitted_radius_px - later.fitted_radius_px) <= 1
            ):
                return (rim.fitted_radius_px + later.fitted_radius_px) / 2, [index, later_index]
            # Conflicting independently visible rims are not resolved by discarding one.
            if distinct:
                break
        previous = index, rim, crop
    raise ValueError("No compatible pair of independent stationary address contours")


def _live_search_radius(  # pylint: disable=too-many-arguments
    images, tracks, lock, bracket, radius, *, native_frames=None,
):
    before, _ = bracket
    try:
        fitted = _address_rim(images, tracks, lock, bracket, radius)
        if native_frames is not None:
            _check_native_address_support(native_frames, [lock], before)
        return fitted.fitted_radius_px, [lock]
    except ValueError as initial_error:
        if not np.isfinite(radius) or radius <= 0:
            raise
        try:
            fitted_radius, support = _independent_address_pair(images, tracks, bracket, radius)
        except ValueError:
            raise initial_error from None
        if native_frames is not None:
            _check_native_address_support(native_frames, support, before)
        return fitted_radius, support


def _native_delivery_sequence(frame):
    """Use native delivery evidence only, never host or source-reader timestamps."""
    sample = getattr(frame, "driver_sample", None)
    if (not isinstance(sample, dict)
            or sample.get("provenance") != "media_foundation_stream_sample"
            or sample.get("discontinuity") is not False):
        raise ValueError(
            "Both original frames need uninterrupted Media Foundation delivery evidence"
        )
    sequence = sample.get("delivery_sequence")
    if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence <= 0:
        raise ValueError("Both original frames need a known Media Foundation delivery sequence")
    return sequence


def _native_contact_sequences(frames, bracket):
    sequences = {index: _native_delivery_sequence(frames[index]) for index in bracket}
    if sequences[bracket[1]] != sequences[bracket[0]] + 1:
        raise ValueError(
            "Departure frames need consecutive Media Foundation delivery sequence numbers"
        )
    return sequences



def _check_native_address_support(frames, support, before):
    # Both address paths must belong to the same uninterrupted run as the
    # last stationary frame. Contiguous retained indexes are not sample IDs.
    try:
        sequences = tuple(
            _native_delivery_sequence(frames[index]) for index in range(support[0], before + 1)
        )
    except (KeyError, ValueError) as error:
        raise ValueError(
            "Address contour support needs continued native delivery into the bracket"
        ) from error
    if any(second != first + 1 for first, second in zip(sequences, sequences[1:])):
        raise ValueError("Address contour support needs continued native delivery into the bracket")


@dataclass(frozen=True)
class _PreparedLiveContact:
    bracket: tuple
    images: tuple
    geometries: tuple
    fits: tuple
    native_sequences: dict
    sources: list
    address_frames: list
    search_radius_px: float
    marker_views: tuple
    rim_samples: tuple


def _prepare_live_contact(profile, observations, report, shot, *, native_media_foundation):
    """Qualify the original endpoints before applying any contact trajectory model."""
    before, after = bracket = shot["departure_bracket_indexes"]
    if after != before + 1:
        raise ValueError("Departure endpoints must be adjacent distinct frames")
    lock = shot.get("lock_frame_index")
    if lock is None or lock >= before:
        raise ValueError("A prior stationary ball lock is required")
    indices = {*bracket, lock, *range(max(0, before - 5), before)}
    frames = {
        index: frame for index, frame, duplicate in observations
        if not duplicate
        and (index in indices or (native_media_foundation and lock <= index < before))
    }
    images = {index: frame.image for index, frame in frames.items() if index in indices}
    tracks = {
        row["index"]: row
        for row in report["frames"]
        if row["index"] in indices
        and not row["duplicate"]
        and row["ball"] is not None
        and row["ball_source"] in ("configured", "dim_ir")
    }
    markers = {
        row["index"]: row for row in shot["local_clubhead"]["frames"] if row["index"] in bracket
    }
    if not all(all(index in lookup for lookup in (images, tracks, markers)) for index in bracket):
        raise ValueError(
            "Both original frames need a directly localized ball and bound marker observations"
        )
    if np.array_equal(images[before], images[after]):
        raise ValueError("Departure endpoint luminance is byte-identical")
    if any(markers[index].get("candidate_policy") == GEOMETRIC_REACQUISITION for index in bracket):
        raise ValueError(
            "The geometric marker reacquisition does not establish a continuous contact pose"
        )
    native_sequences = _native_contact_sequences(frames, bracket) if native_media_foundation else {}
    sources = [tracks[index]["ball_source"] for index in bracket]
    address_frames = []
    try:
        radius = shot["ball_lock_radius_px"]
        if "dim_ir" in sources:
            # Fallback detection localizes search only; it is not raw contour evidence.
            radius, address_frames = _live_search_radius(
                images, tracks, lock, bracket, radius,
                native_frames=frames if native_media_foundation else None,
            )
        endpoints = [
            _endpoint(profile, images[index], tracks[index]["ball"], radius, markers[index])
            for index in bracket
        ]
    except (cv.error, np.linalg.LinAlgError) as error:
        raise ValueError("Optical or face geometry could not be resolved") from error
    geometries, fits, rim_samples = zip(*endpoints, strict=True)
    return _PreparedLiveContact(
        tuple(bracket), tuple(images[index] for index in bracket),
        geometries, fits, native_sequences, sources, address_frames, radius,
        tuple(markers[index] for index in bracket), rim_samples,
    )


def estimate_live_metric(profile, observations, report, shot, *, native_media_foundation=False):
    """Use only the distinct adjacent departure images retained by the worker."""
    prepared = _prepare_live_contact(
        profile, observations, report, shot, native_media_foundation=native_media_foundation,
    )
    try:
        outcome = solve_live_contact_bracket(profile, *prepared.geometries)
    except (cv.error, np.linalg.LinAlgError) as error:
        raise ValueError("Optical or face geometry could not be resolved") from error
    if outcome is None:
        raise ValueError("The estimated contact leaves the outline or sensitivity limits")
    address_support = (
        {"address_rim_support_frame_indexes": prepared.address_frames}
        if len(prepared.address_frames) > 1 else {}
    )
    return {
        "status": "calibrated_input_estimate",
        "hypothesis_method": "automatic_optical_rim_and_approach_crossing",
        "optical_evidence": "automatically_corroborated_contour_candidate",
        "physically_validated": False,
        "sensor_contact_time_known": False,
        "departure_bracket_indexes": list(prepared.bracket),
        "outline_xy_mm": [list(point) for point in profile.outline_xy_mm],
        "club_model_id": profile.face.model_id,
        "geometry_revision": profile.revision,
        "impact": asdict(outcome),
        "fit_diagnostics": {
            "schema": "openflight-live-face-fit-diagnostics-v1",
            "endpoints": [
                {
                    "frame_index": index, **fit,
                    **({"native_delivery_sequence": prepared.native_sequences[index]}
                       if prepared.native_sequences else {}),
                }
                for index, fit in zip(prepared.bracket, prepared.fits, strict=True)
            ],
            **address_support,
        },
        **(
            {
                "address_rim_frame_index": prepared.address_frames[-1],
                "ball_localization_sources": prepared.sources,
                **address_support,
            }
            if "dim_ir" in prepared.sources
            else {}
        ),
    }
