"""Small, coordinate-free summary of what the live replay had at departure."""

_SOURCES = ("configured", "dim_ir", "ambiguous", "not_detected")
_COUNTS = {
    "observed": "strong_observed", "weak_observed": "weak_observed", "estimated": "estimated",
}


def _marker_counts(row, marker_count):
    evidence, flags = row.get("marker_evidence"), row.get("observed")
    if (marker_count not in (4, 5) or not isinstance(evidence, list)
            or not isinstance(flags, list) or len(evidence) != marker_count
            or len(flags) != marker_count):
        return None
    counts = dict.fromkeys(_COUNTS.values(), 0)
    for category, observed in zip(evidence, flags):
        if not isinstance(category, str) or category not in _COUNTS:
            return None
        if observed is not (category != "estimated"):
            return None
        counts[_COUNTS[category]] += 1
    return counts


def _summarize_frame(index, retained, reported, matched, marker_count):
    row = reported.get(index, {})
    state, source, counts = "unavailable", "unavailable", None
    if retained.get(index) is True or row.get("duplicate") is True:
        state = "duplicate"
    elif retained.get(index) is False and row.get("duplicate") is False:
        state = "distinct_original"
        if row.get("ball_source") in _SOURCES:
            source = row["ball_source"]
        counts = _marker_counts(matched.get(index, {}), marker_count)
    return {
        "frame_index": index, "frame_state": state, "ball_localization": source,
        "marker_evidence": counts,
    }


def summarize_contact_evidence(observations, report, shot, bracket, *, metric_profile_ready):
    """Describe departure observations without turning frame indexes into sensor times."""
    before, after = bracket
    interior = range(before + 1, min(after, before + 9))
    wanted = {*bracket, *interior}
    retained = {i: duplicate for i, _, duplicate in observations if i in wanted}
    reported = {r["index"]: r for r in report["frames"] if r["index"] in wanted}
    local = shot["local_clubhead"] if shot else {}
    matched = {r["index"]: r for r in local.get("frames", ()) if r["index"] in wanted}

    def summarize(index):
        return _summarize_frame(index, retained, reported, matched, local.get("marker_count"))

    result = {
        "schema": "openflight-live-contact-evidence-v1",
        "endpoints": [summarize(index) for index in bracket], "metric_profile_ready": metric_profile_ready,
    }
    if after > before + 1:
        result["intervening_frames"] = {
            "count": after - before - 1, "truncated": len(interior) < after - before - 1,
            "rows": [summarize(index) for index in interior],
        }
    return result


def add_withheld_optical_review(summary, observations, report, shot):
    """Check original pixels for an explanation without changing shot or measurement acceptance."""
    from math import isfinite

    import cv2 as cv
    from numpy.linalg import LinAlgError

    from .real_shot_live_optical import live_optical_rim

    radius = (shot or {}).get("ball_lock_radius_px")
    if type(radius) not in (int, float) or not isfinite(radius) or radius <= 0:
        return
    rows = [
        row for row in [*summary["endpoints"], *summary.get("intervening_frames", {}).get("rows", ())]
        if row["frame_state"] == "distinct_original" and row["ball_localization"] in ("configured", "dim_ir")
    ]
    wanted = {row["frame_index"] for row in rows}
    images = {index: frame.image for index, frame, duplicate in observations
              if not duplicate and index in wanted}
    candidates = {row["index"]: row["ball"] for row in report["frames"]
                  if row["index"] in wanted and not row["duplicate"] and isinstance(row.get("ball"), dict)}
    for row in rows:
        index = row["frame_index"]
        if index not in images or index not in candidates:
            continue
        ball = candidates[index]
        apparent = ball.get("radius")
        if type(apparent) not in (int, float) or not isfinite(apparent) or apparent <= 0:
            continue
        review = {"track_radius_px": round(apparent, 2), "address_track_radius_px": round(radius, 2)}
        try:
            candidate = live_optical_rim(images[index], ball, radius)
        except ValueError as error:
            review.update(status="withheld", reason=str(error))
        except (cv.error, LinAlgError):
            review.update(status="withheld", reason="Original luminance could not be analyzed")
        else:
            review.update(status="candidate_requires_review", sample_count=len(candidate.samples_xy_px))
        row["optical_review"] = review
