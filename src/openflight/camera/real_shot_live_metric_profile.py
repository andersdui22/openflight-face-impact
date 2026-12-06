"""Bind a live club's ordered image reference to supplied measured geometry."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from itertools import permutations

import numpy as np

from .checkerboard_calibration import CheckerboardCalibration
from .club_face_model import ClubFaceModel, ClubFamily, FaceSurface
from .real_shot_contact_evidence_draft import _face_reference, _positive, _text
from .real_shot_marker_profile import marker_profile
from .real_shot_multiview_calibration import _recording_candidate
from .real_shot_pose_3d import solve_bound_landmark_pose
from .synthetic_face_landmark_pose import AmbiguousLandmarkPose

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
    face_handedness: str | None = None


def canonical_face_coordinates(points, handedness):
    """Adapt anatomical toe/top/outward coordinates to a proper rigid solver frame.

    Viewed from the striking side, a right-handed club's toe is screen-left.
    In optical right/down/forward, toe × top therefore points into the face.
    Flip only the anatomical X at this boundary, so solver +Z remains outward.
    The same reflection maps canonical X back to toe-positive output.
    """
    axes = (-1., 1.) if handedness == "right" else (1., 1.)
    coordinates = np.asarray(points, dtype=float)
    signs = (*axes, 1.) if coordinates.shape[-1] == 3 else axes
    return coordinates * signs


def _digest(document):
    raw = json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def _geometry_inputs(manifest, club, setup):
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
    if set(setup) - {"face_handedness"} != allowed or setup["schema"] != "openflight-live-metric-setup-v1":
        raise ValueError("Use the reviewed live measurement setup")
    handedness = setup.get("face_handedness")
    if "face_handedness" in setup and handedness not in ("left", "right"):
        raise ValueError("Choose left or right club handedness for the measured face axes")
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
    return calibration, reference, model, outline, points, handedness


def _reference_pose(calibration, pixels, marker_xyz, handedness, *, max_rms=1.5):
    return solve_bound_landmark_pose(
        calibration, canonical_face_coordinates(marker_xyz, handedness), pixels,
        image_size=calibration.image_size, max_rms_px=max_rms, min_margin_px=0.1,
    )


def _known_reference_anchors(rows, markers):
    if not isinstance(rows, (list, tuple)) or len(rows) > len(markers):
        raise ValueError("Supply the known reference anchors as a list of distinct saved slots")
    result = {}
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"reference_index", "marker_id"}:
            raise ValueError("Each known anchor needs a saved slot and its measured label")
        slot, marker = row["reference_index"], row["marker_id"]
        slot_is_index = isinstance(slot, int) and not isinstance(slot, bool)
        valid_slot = slot_is_index and 0 <= slot < len(markers)
        valid_label = isinstance(marker, str) and marker in markers
        if not valid_slot or not valid_label or slot in result or marker in seen:
            raise ValueError("Known anchors must bind distinct saved slots and measured labels")
        result[slot] = marker
        seen.add(marker)
    return result


def suggest_live_reference_binding(manifest, club, setup, *, reference_anchors=()):
    """Offer one unambiguous fit-derived ordering, not a confirmed physical identity."""
    calibration, reference, _, _, points, handedness = _geometry_inputs(manifest, club, setup)
    if handedness is None:
        raise ValueError("Choose club handedness before suggesting marker identities")
    if len(points) != len(reference):
        raise ValueError("Measured points must match the saved reference count")
    anchors = _known_reference_anchors(reference_anchors, points)
    ranked = []
    closest_ambiguous = None
    for order in permutations(points):
        if any(order[slot] != marker for slot, marker in anchors.items()):
            continue
        try:
            fit = _reference_pose(
                calibration, reference, [points[name] for name in order], handedness,
            )
        except AmbiguousLandmarkPose as error:
            if closest_ambiguous is None or error.best_rms_px < closest_ambiguous.best_rms_px:
                closest_ambiguous = error
            continue
        except ValueError:
            continue
        ranked.append((fit.rms_px, order))
    ranked.sort()
    assignment_margin_px = 0.35
    if closest_ambiguous is not None and (
        not ranked or closest_ambiguous.best_rms_px - ranked[0][0] < assignment_margin_px
    ):
        raise ValueError(
            "Marker identities are ambiguous. Verify the assignment visually."
        ) from closest_ambiguous
    if (
        not ranked or ranked[0][0] > 1.0 or
        (len(ranked) > 1 and ranked[1][0] - ranked[0][0] < assignment_margin_px)
    ):
        raise ValueError(
            "No unique marker assignment. Verify the measured labels and reference image."
        )
    rms, order = ranked[0]
    return {
        "reference_marker_ids": list(order), "reference_fit_rms_px": rms, "physically_validated": False,
    }


def prepare_live_metric_profile(manifest, club, setup):
    """Check a one-time explicit marker correspondence against saved optics and pixels."""
    if not isinstance(setup, dict) or setup.get("reference_confirmed") is not True:
        raise ValueError("Confirm the visible reference identities before using measured geometry")
    calibration, reference, model, outline, points, handedness = _geometry_inputs(manifest, club, setup)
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
    pose = _reference_pose(calibration, reference, landmarks, handedness)
    ball_radius = _positive(setup, "ball_radius_mm")
    ball_radius_source = _text(setup, "ball_radius_source")
    marker_binding_source = _text(setup, "marker_binding_source")
    face = ClubFaceModel(
        **{**model, "family": ClubFamily(model["family"]), "surface": FaceSurface(model["surface"])}
    )
    revision = _digest(
        [manifest["identity"]["opened"], manifest["mode"], club["club"],
         sha256(club["calibration_json"].encode()).hexdigest(), reference, setup]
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
        face_handedness=handedness,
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
        **({"face_handedness": profile.face_handedness} if profile.face_handedness else {}),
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
