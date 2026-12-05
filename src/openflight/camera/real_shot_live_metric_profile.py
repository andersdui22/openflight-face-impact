"""Bind a live club's ordered image reference to supplied measured geometry."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256

import numpy as np

from .checkerboard_calibration import CheckerboardCalibration
from .club_face_model import ClubFaceModel, ClubFamily, FaceSurface
from .real_shot_contact_evidence_draft import _face_reference, _positive, _text
from .real_shot_marker_profile import marker_profile
from .real_shot_multiview_calibration import _recording_candidate
from .real_shot_pose_3d import solve_bound_landmark_pose

# pylint: disable=protected-access


@dataclass(frozen=True)
class LiveMetricProfile:
    """Source-bound model and ball radius; software preparation, not physical accuracy."""

    calibration: CheckerboardCalibration
    face: ClubFaceModel
    outline_xy_mm: tuple
    marker_ids: tuple
    marker_xyz_mm: tuple
    reference_xy_px: tuple
    ball_radius_mm: float
    ball_radius_source: str
    marker_binding_source: str
    revision: str
    reference_fit_rms_px: float


def _digest(document):
    raw = json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def prepare_live_metric_profile(manifest, club, setup):
    """Check a one-time explicit marker correspondence against saved optics and pixels."""
    if not isinstance(club, dict) or not isinstance(setup, dict):
        raise ValueError("Select a saved club and its reviewed live measurement setup")
    allowed = {
        "schema",
        "face_reference",
        "marker_ids_in_face_order",
        "reference_marker_ids",
        "marker_binding_source",
        "reference_confirmed",
        "ball_radius_mm",
        "ball_radius_source",
    }
    if set(setup) != allowed or setup["schema"] != "openflight-live-metric-setup-v1":
        raise ValueError("Use the reviewed live measurement setup")
    if setup["reference_confirmed"] is not True:
        raise ValueError("Confirm the visible reference identities before using measured geometry")
    mode = manifest["mode"]
    opened = manifest.get("identity", {}).get("opened")
    if not opened or club.get("camera_identity") != opened or club.get("mode") != mode:
        raise ValueError("Live calibration requires the same camera and exact native mode")
    raw = club.get("calibration_json")
    image_size = (mode["width"], mode["height"])
    reference = marker_profile(club, image_size)["reference_px"]
    _, calibration = _recording_candidate(
        raw, {**manifest, "id": manifest.get("id", manifest.get("camera_session_id", ""))}
    )
    model, outline, points = _face_reference(setup)
    order = setup["reference_marker_ids"]
    if (
        not isinstance(order, list)
        or len(order) != len(reference)
        or not all(isinstance(name, str) for name in order)
        or len(set(order)) != len(order)
        or set(order) != set(points)
    ):
        raise ValueError("Bind each reference pixel to a distinct measured marker identity")
    landmarks = [points[name] for name in order]
    pose = solve_bound_landmark_pose(
        calibration,
        landmarks,
        reference,
        image_size=image_size,
        max_rms_px=1.5,
        min_margin_px=0.1,
    )
    ball_radius = _positive(setup, "ball_radius_mm")
    ball_radius_source = _text(setup, "ball_radius_source")
    marker_binding_source = _text(setup, "marker_binding_source")
    face = ClubFaceModel(
        **{**model, "family": ClubFamily(model["family"]), "surface": FaceSurface(model["surface"])}
    )
    revision = _digest(
        [opened, mode, club["club"], sha256(raw.encode()).hexdigest(), reference, setup]
    )
    return LiveMetricProfile(
        calibration=calibration,
        face=face,
        outline_xy_mm=tuple(tuple(map(float, row)) for row in np.asarray(outline)),
        marker_ids=tuple(order),
        marker_xyz_mm=tuple(tuple(row) for row in landmarks),
        reference_xy_px=tuple(tuple(row) for row in reference),
        ball_radius_mm=ball_radius,
        ball_radius_source=ball_radius_source,
        marker_binding_source=marker_binding_source,
        revision=revision,
        reference_fit_rms_px=pose.rms_px,
    )



def check_replay_calibration(manifest, club_id, club):
    """Match the exact calibration used by a locally retained automatic clip."""
    event = manifest.get("automatic_shot") or {}
    expected = event.get("replay_calibration_revision") or event.get("calibration_id")
    if manifest.get("capture_purpose") != "automatic_shot_window" or not expected:
        raise ValueError("This recording does not identify an original reviewed calibration")
    if not club_id or club_id != event.get("club_id"):
        raise ValueError("This recording belongs to a different club profile")
    if not isinstance(club, dict):
        raise ValueError("The original club profile is not available")
    prepared = prepare_live_metric_profile(manifest, club, club.get("live_metric_setup"))
    if prepared.revision != expected:
        raise ValueError("The saved calibration has changed since this recording")
    return {"revision": prepared.revision, "physically_validated": False}


def calibration_receipt(profile):
    """Serialize only reviewed numerical inputs, never the source images."""
    return {
        "revision": profile.revision,
        "image_size_px": profile.calibration.image_size,
        "camera_matrix": profile.calibration.camera_matrix.tolist(),
        "distortion": profile.calibration.distortion.tolist(),
        "optics_fit_rms_px": profile.calibration.fit_rms_px,
        "optics_validation_rms_px": profile.calibration.validation_rms_px,
        "face": asdict(profile.face),
        "outline_xy_mm": profile.outline_xy_mm,
        "reference_markers": [
            {"id": label, "xyz_mm": xyz, "reference_xy_px": xy}
            for label, xyz, xy in zip(profile.marker_ids, profile.marker_xyz_mm, profile.reference_xy_px, strict=True)
        ],
        "ball_radius_mm": profile.ball_radius_mm,
        "ball_radius_source": profile.ball_radius_source,
        "marker_binding_source": profile.marker_binding_source,
        "reference_fit_rms_px": profile.reference_fit_rms_px,
        "physically_validated": False,
    }
