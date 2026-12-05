"""Commit compact, server-produced contact reviews to the existing session archive."""

import json
from datetime import datetime, timezone
from hashlib import sha256

from .offline_session_archive import OfflineSessionArchive

METRIC_REVIEW_KIND = "real_metric_review"


def _digest(value):
    normalized = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return sha256(normalized.encode()).hexdigest()


def _profile(selection):
    keys = ("playerId", "playerName", "clubId", "clubName")
    if (not isinstance(selection, dict) or selection.get("guest") is not False
            or any(not isinstance(selection.get(key), str)
                   or not 1 <= len(selection[key].strip()) <= 80
                   for key in keys)):
        raise ValueError("Choose a saved player and club before archiving the review")
    return {key: selection[key].strip() for key in keys} | {"guest": False}


def save_metric_review(archive: OfflineSessionArchive, manifest, evidence, result, selection):
    """Save input provenance, geometry revision and the result, not camera pixels."""
    profile = _profile(selection)
    analysis_sha = result["analysis_sha"]
    bound = evidence.get("bound_image_evidence", {})
    geometry_revision = _digest([
        manifest.get("identity", {}).get("opened"), manifest["mode"], manifest["source"],
        evidence["face"], evidence["outline_xy_mm"],
        evidence["ball_radius_mm"], bound.get("optics_candidate"),
        bound.get("measured_marker_xyz_mm"),
    ])
    session_id = manifest["camera_session_id"]
    bracket = result["departure_bracket_indexes"]
    identity = [result["recording_id"], bracket, result["calibration_id"], geometry_revision,
                profile["playerId"], profile["clubId"], result["status"]]
    entry = {
        **result,
        "algorithm_version": analysis_sha,
        "session_id": session_id,
        "shot_id": "metric-" + _digest(identity),
        "recording_started_utc_unix_ns": (
            str(manifest["created_unix_ns"]) if "created_unix_ns" in manifest else None
        ),
        "measurement_status": result["status"],
        "failure_reason": None if result["impact"] else "insufficient_contact_evidence",
        "profile": profile,
        "geometryRevision": geometry_revision,
        "savedAt": datetime.now(timezone.utc).isoformat(),
        "recording_source": manifest["source"],
    }
    return archive.save(
        entry,
        {"capture_app_sha": manifest.get("app_sha"), "frame_sha256": evidence["frame_sha256"],
         "review_sha256": _digest(evidence)},
        kind=METRIC_REVIEW_KIND,
    )


def recent_metric_reviews(archive: OfflineSessionArchive, offset, filters=None):
    """Return recent review metadata; media and raw observations are not part of this archive."""
    rows = archive.recent_shots(METRIC_REVIEW_KIND, limit=201, offset=offset, filters=filters)
    return {"has_older": len(rows) > 200, "shots": [row["evidence"] for row in rows[-200:]],
            "options": archive.outcome_filter_options(METRIC_REVIEW_KIND)}


def recent_live_outcomes(archive: OfflineSessionArchive, offset, filters=None, *, excluded=False):
    """Read confirmed automatic outcomes as metadata, retaining source and abstention labels."""
    rows = archive.recent_shots("real_live", limit=201, offset=offset, filters=filters, excluded=excluded)
    return {
        "has_older": len(rows) > 200,
        "shots": [{**row["evidence"], "savedAt": row["saved_at_utc"],
                   "source": row["provenance"].get("source"),
                   **({"excluded_at_utc": row["excluded_false_registration"]} if excluded else {})}
                  for row in rows[-200:]],
        "options": archive.outcome_filter_options("real_live", excluded=excluded),
    }


def latest_eligible_live_impact(archive: OfflineSessionArchive, reference):
    """Reuse the archive's plotted-estimate eligibility in the same live binding."""
    from .real_shot_metric_analytics import live_estimate_export_check

    keys = ("session_id", "shot_id", "player_id", "club_id", "calibration_revision", "recording_source")
    if not isinstance(reference, dict) or not all(
        isinstance(reference.get(key), str) and reference[key] for key in keys
    ):
        return None
    eligible = live_estimate_export_check()
    for row in archive.live_impact_candidates(*(reference[key] for key in keys)):
        if eligible(row) is not None:
            return {**row["evidence"], "recording_source": row["provenance"]["source"]}
    return None
