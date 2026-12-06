"""Small, coordinate-free summary of what the live replay had at departure."""

from .real_shot_marker_profile import CONFLICTING_CONTINUITY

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


def _marker_conflict(row):
    return (
        row.get("status") == "ambiguous"
        and row.get("marker_assignment_reason") == CONFLICTING_CONTINUITY
        and row.get("positions_px") == []
        and row.get("observed") == []
    )


def _summarize_frame(index, retained, reported, matched, marker_count):
    row = reported.get(index, {})
    state, source, counts = "unavailable", "unavailable", None
    marker = matched.get(index, {})
    if retained.get(index) is True or row.get("duplicate") is True:
        state = "duplicate"
    elif retained.get(index) is False and row.get("duplicate") is False:
        state = "distinct_original"
        if row.get("ball_source") in _SOURCES:
            source = row["ball_source"]
        counts = _marker_counts(marker, marker_count)
    return {
        "frame_index": index, "frame_state": state, "ball_localization": source,
        "marker_evidence": counts,
        **({"marker_assignment_reason": CONFLICTING_CONTINUITY}
           if state == "distinct_original" and counts is None and _marker_conflict(marker) else {}),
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



def add_withheld_native_address_review(summary, observations, report, shot):
    """Report stationary support separately; neither endpoint nor an estimate is filled."""
    import cv2 as cv
    from numpy.linalg import LinAlgError

    from .live_stationary_rim_review import review_native_stationary_address

    if not shot or not isinstance(shot.get("ball_lock_px"), (list, tuple)):
        return
    try:
        result = review_native_stationary_address(observations, report, shot)
    except (cv.error, LinAlgError):  # pylint: disable=no-member
        receipt = {
            "status": "withheld", "reason": "Stationary original luminance could not be analyzed",
        }
    except ValueError as error:
        receipt = {"status": "withheld", "reason": str(error)}
    else:
        receipt = {
            "status": "stationary_candidate_requires_review",
            "frame_indexes": list(result.frame_indexes),
            "native_delivery_sequences": list(result.delivery_sequences),
            "original_luma_sha256": list(result.original_luma_sha256),
            "supported_sectors": len(result.rim.support),
            "angular_span_deg": round(result.rim.angular_span_deg, 1),
        }
    summary["stationary_address_optical_review"] = receipt


def saved_tracking_trace(observations, report, shot):
    """Export the processing window's observed and estimated pixels without re-analysis."""
    local = shot["local_clubhead"] if shot else {}
    fitted = {row["index"]: row for row in local.get("frames", ())}
    frames = {row["index"]: row for row in report["frames"]}
    rows = []
    for index, frame, duplicate in observations:
        sample = frame.driver_sample or {}
        row = frames.get(index) or {}
        item = {
            "frame_index": index,
            "host_arrival_ns": getattr(frame, "host_timestamp_ns", None),
            "driver_sample_time_100ns": sample.get("sample_time_100ns"),
            "delivery_sequence": sample.get("delivery_sequence"),
            "duplicate_luminance": duplicate,
            "ball_source": "duplicate" if duplicate else row.get("ball_source", "unavailable"),
            "ball_observation_px": None,
            "marker_observations": [],
            "estimated_markers": [],
        }
        if not duplicate:
            ball = row.get("ball")
            if ball:
                item["ball_observation_px"] = {key: float(ball[key]) for key in ("x", "y", "radius")}
            marker = fitted.get(index)
            if marker is not None and _marker_conflict(marker):
                item["marker_assignment_reason"] = CONFLICTING_CONTINUITY
            positions = marker.get("positions_px", ()) if marker else row.get("marker_positions_px", ())
            observed = marker.get("observed", ()) if marker else row.get("marker_positions_observed", ())
            strength = marker.get("marker_evidence", ()) if marker else ()
            for slot, (position, measured) in enumerate(zip(positions, observed)):
                if position is None:
                    continue
                point = {"slot": slot + 1, "xy_px": [float(x) for x in position]}
                if measured:
                    point["quality"] = "weak" if slot < len(strength) and strength[slot] == "weak_observed" else "observed"
                    item["marker_observations"].append(point)
                else:
                    item["estimated_markers"].append(point)
        rows.append(item)
    return {
        "schema": "openflight-live-tracking-trace-v1",
        "marker_slots_are_physical_ids": False,
        "sensor_exposure_timing_verified": False,
        "estimate_units": "image_pixels",
        "frames": rows,
    }
