"""Generate metric-contact hypotheses from explicitly bound image evidence."""

import cv2 as cv
import numpy as np

from .checkerboard_calibration import CheckerboardCalibration
from .real_shot_metric import ContactHypothesis
from .real_shot_pose_3d import estimate_bound_ball_position, solve_bound_landmark_pose
from .rigid_frame import RigidFrameTransform

# OpenCV members are supplied by the native extension.
# pylint: disable=no-member


def _optics(manifest, document):
    candidate = document["optics_candidate"]
    mode = manifest["mode"]
    if (candidate.get("schema") != "openflight-real-shot-calibration-candidate-v1"
            or candidate.get("camera_identity") != manifest["identity"]["opened"]
            or candidate.get("mode") != mode):
        raise ValueError("Contact optics must match the recording device and native mode")
    raw = candidate["optics"]
    calibration = CheckerboardCalibration(
        (mode["width"], mode["height"]), np.asarray(raw["camera_matrix"]),
        np.asarray(raw["distortion"]), raw["fit_rms_px"], tuple(raw["held_out_rms_px"]),
    )
    if (len(calibration.validation_rms_px) < 3 or not all(
        np.isfinite(v) and 0 <= v <= 1.0 for v in calibration.validation_rms_px
    )):
        raise ValueError("Contact optics require held-out validation evidence")
    return calibration


def _endpoint(calibration, document, item):
    markers = document["measured_marker_xyz_mm"]
    observations = item.get("markers")
    if (not isinstance(markers, dict) or not isinstance(observations, list)
            or not 4 <= len(observations) <= 8):
        raise ValueError("Each endpoint needs at least four bound, observed marker identities")
    identities = [observation["id"] for observation in observations]
    if (len(set(identities)) != len(identities) or any(
        observation.get("status") != "observed" or observation["id"] not in markers
        for observation in observations
    )):
        raise ValueError("Use unique measured IDs, not weak or estimated dots")
    pose = solve_bound_landmark_pose(
        calibration, [markers[name] for name in identities], [obs["xy_px"] for obs in observations],
        image_size=calibration.image_size, max_rms_px=1.5, min_margin_px=0.1,
    )
    rim = item.get("silhouette_rim_px")
    if (item.get("ball_pixel_evidence") != "observed_silhouette_rim"
            or not isinstance(rim, list) or not 8 <= len(rim) <= 128):
        raise ValueError("Use an observed optical silhouette, not the IR-highlight center")
    ball = estimate_bound_ball_position(
        calibration, rim, image_size=calibration.image_size, radius_mm=document["ball_radius_mm"],
        max_residual_rad=0.0015,
    )
    return pose.camera_from_face, ball.center_camera_mm


def _interpolated_rigid(first, second, fractions):
    relative, _ = cv.Rodrigues(first.rotation.T @ second.rotation)
    if np.linalg.norm(relative) >= np.pi - 0.001:
        raise ValueError("Endpoint rotation does not support a unique interpolation")
    for fraction in fractions:
        rotation_step, _ = cv.Rodrigues(relative * fraction)
        yield fraction, RigidFrameTransform(
            first.rotation @ rotation_step,
            first.translation_mm + fraction * (second.translation_mm - first.translation_mm),
        )


def _interpolate(left, right, fractions):
    first, a = left
    second, b = right
    for fraction, pose in _interpolated_rigid(first, second, fractions):
        yield ContactHypothesis(pose, a + fraction * (b - a))


def bound_image_contact_hypotheses(manifest, document):
    """Estimate hypotheses at supplied phases, never infer a verified contact timestamp."""
    data = document["bound_image_evidence"]
    if not isinstance(data, dict):
        raise ValueError("Supply calibrated endpoint observations")
    binding_source = data.get("marker_binding_source")
    if not isinstance(binding_source, str) or not binding_source.strip():
        raise ValueError("Supply the physical marker-to-image binding evidence source")
    calibration = _optics(manifest, data)
    bracket = document["departure_bracket_indexes"]
    endpoints = data.get("endpoints")
    if (not isinstance(endpoints, list) or len(endpoints) != 2 or any(
        not isinstance(item, dict) for item in endpoints
    ) or [item.get("index") for item in endpoints] != bracket):
        raise ValueError("Supply observations from each of the two departure endpoints")
    fractions = data.get("phase_hypotheses")
    if (not isinstance(fractions, list) or not 3 <= len(fractions) <= 24 or any(
        isinstance(value, bool) or not isinstance(value, (int, float))
        or not 0 <= value <= 1 for value in fractions
    ) or len(set(fractions)) != len(fractions)):
        raise ValueError("Supply three or more independent fractional phase hypotheses in [0, 1]")
    evidence = data.get("phase_model_evidence")
    if not isinstance(evidence, str) or not evidence.strip():
        raise ValueError("Supply the basis for the fractional phase hypotheses")
    left, right = [_endpoint(calibration, {**data, "ball_radius_mm": document["ball_radius_mm"]}, x)
                   for x in endpoints]
    return list(_interpolate(left, right, fractions))
