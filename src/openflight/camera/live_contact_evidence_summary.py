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


def summarize_contact_evidence(observations, report, shot, bracket, *, metric_profile_ready):
    """Describe the exact saved endpoints without turning detections into measurements."""
    retained = {i: duplicate for i, _, duplicate in observations if i in bracket}
    reported = {r["index"]: r for r in report["frames"] if r["index"] in bracket}
    local = shot["local_clubhead"] if shot else {}
    matched = {r["index"]: r for r in local.get("frames", ()) if r["index"] in bracket}
    endpoints = []
    for index in bracket:
        row = reported.get(index, {})
        state, source, counts = "unavailable", "unavailable", None
        if retained.get(index) is True or row.get("duplicate") is True:
            state = "duplicate"
        elif retained.get(index) is False and row.get("duplicate") is False:
            state = "distinct_original"
            if row.get("ball_source") in _SOURCES:
                source = row["ball_source"]
            counts = _marker_counts(matched.get(index, {}), local.get("marker_count"))
        endpoints.append({
            "frame_index": index, "frame_state": state, "ball_localization": source,
            "marker_evidence": counts,
        })
    return {
        "schema": "openflight-live-contact-evidence-v1",
        "endpoints": endpoints, "metric_profile_ready": metric_profile_ready,
    }
