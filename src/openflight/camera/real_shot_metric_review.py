"""Bind a calibrated-input impact review to raw frame evidence.

This entry point never derives physical calibration from the current 2D
replay. A review is not a validated physical measurement.
"""

from dataclasses import asdict

import numpy as np

from .club_face_model import ClubFaceModel, ClubFamily, FaceSurface
from .real_shot_metric import ContactHypothesis, estimate_face_impact
from .rigid_frame import RigidFrameTransform


def _hypothesis(data):
    if not isinstance(data, dict):
        raise ValueError("Contact hypothesis must contain a rigid pose and 3D ball centre")
    return ContactHypothesis(
        RigidFrameTransform(data["rotation"], data["translation_mm"]),
        data["ball_center_camera_mm"],
    )


def review_metric_impact(manifest, document):
    """Review independently calibrated hypotheses tied to adjacent original frames."""
    if (not isinstance(document, dict)
            or document.get("schema") != "openflight-contact-evidence-v1"
            or document.get("recording_id") != manifest["id"]):
        raise ValueError("Contact evidence does not belong to this recording")
    for key in ("calibration_id", "pose_evidence", "ball_evidence"):
        if not isinstance(document.get(key), str) or not document[key].strip():
            raise ValueError(f"Supply independent calibrated contact evidence: {key}")
    bracket = document.get("departure_bracket_indexes")
    if (not isinstance(bracket, list) or len(bracket) != 2
            or any(not isinstance(i, int) or isinstance(i, bool) for i in bracket)
            or bracket[1] != bracket[0] + 1):
        raise ValueError("Contact review requires an adjacent departure bracket")
    entries = {entry["index"]: entry["sha256"] for entry in manifest["frames"]}
    hashes = [entries.get(i) for i in bracket]
    if None in hashes or len(set(hashes)) != 2 or hashes != document.get("frame_sha256"):
        raise ValueError("Contact evidence frame hashes do not match distinct recording frames")
    if "bound_image_evidence" in document:
        from .real_shot_contact_geometry import bound_image_contact_hypotheses

        if "hypotheses" in document:
            raise ValueError("Choose either bound image evidence or explicit 3D hypotheses")
        poses = bound_image_contact_hypotheses(manifest, document)
        method = "bound_marker_and_silhouette_interpolation"
    else:
        hypotheses = document.get("hypotheses")
        if not isinstance(hypotheses, list) or not 3 <= len(hypotheses) <= 24:
            raise ValueError("Provide one nominal and at least two calibrated contact alternatives")
        poses = [_hypothesis(data) for data in hypotheses]
        method = "independent_3d_hypotheses"
    face_data = dict(document["face"])
    face_data["family"] = ClubFamily(face_data["family"])
    face_data["surface"] = FaceSurface(face_data["surface"])
    face = ClubFaceModel(**face_data)
    if not isinstance(document.get("ball_radius_mm"), (int, float)):
        raise ValueError("Supply the measured ball radius")
    outline = np.asarray(document["outline_xy_mm"])
    result = estimate_face_impact(
        face, outline, document["ball_radius_mm"],
        poses[0], poses[1:],
        tangency_tolerance_mm=document["tangency_tolerance_mm"],
        max_spread_mm=document["max_spread_mm"],
    )
    status = "calibrated_input_estimate" if result is not None else "insufficient_contact_evidence"
    return {
        "status": status,
        "hypothesis_method": method,
        "sensor_contact_time_known": False,
        "recording_id": manifest["id"], "departure_bracket_indexes": bracket,
        "calibration_id": document["calibration_id"], "club_model_id": face.model_id,
        "physically_validated": False,
        "outline_xy_mm": outline.tolist() if result is not None else None,
        "impact": asdict(result) if result is not None else None,
    }
