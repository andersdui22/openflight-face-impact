"""Profile-based four/five dot association, confined to the real-shot replay."""

from functools import lru_cache
from itertools import combinations, permutations

import cv2 as cv
import numpy as np

# pylint: disable=no-member


def marker_profile(data, image_size):
    """Validate an operator-labelled image reference without claiming physical calibration."""
    if not isinstance(data, dict):
        raise ValueError("Choose a club marker profile")
    club, ref = data.get("club"), data.get("reference_px")
    if not isinstance(club, str) or not club.strip() or len(club) > 80:
        raise ValueError("Enter a club name or ID")
    if not isinstance(ref, list) or len(ref) not in (4, 5):
        raise ValueError("Enter four or five ordered marker reference pixels")
    points = np.asarray(ref)
    if (points.shape != (len(ref), 2) or points.dtype.kind not in "iuf"
            or not np.isfinite(points).all() or np.any(points < 0)
            or np.any(points >= np.asarray(image_size))):
        raise ValueError("Reference pixels must be finite XY pairs inside the recording image")
    hull = cv.convexHull(points.astype(np.float32))
    distances = np.linalg.norm(points[:, None] - points, axis=2)[np.triu_indices(len(points), 1)]
    if min(distances) < 4 or cv.contourArea(hull) < 64 or len(hull) < 4:
        raise ValueError("Reference dots must be distinct and span a four-corner pattern")
    return {
        "club": club.strip(), "reference_px": points.tolist(),
        "identity_basis": "operator_2d_reference",
    }


def _angle(delta):
    return float((delta + 180) % 360 - 180)


@lru_cache(maxsize=15)
def _candidate_order_indices(candidate_count, count):
    """Reuse the bounded permutation layout without caching any frame data."""
    indices = np.asarray(list(permutations(range(candidate_count), count)), dtype=np.uint8)
    indices.flags.writeable = False
    return indices


def _template_matches(ref, candidates, count, previous, strong):
    # Index the current frame in the same order as permutations(candidates, count).
    orders = candidates[_candidate_order_indices(len(candidates), count)]
    if strong is not None:
        orders = orders[np.count_nonzero(np.isin(orders, strong), axis=1) >= 3]
        if orders.size == 0:
            return
    order_mean = orders.mean(axis=1)
    target_centered = orders - order_mean[:, None]
    for indices in combinations(range(len(ref)), count):
        source = ref[list(indices)]
        centered = source - source.mean()
        scaling = target_centered @ centered.conj() / np.vdot(centered, centered).real
        angular = np.angle(scaling, deg=True)
        allowed = (np.abs(scaling) >= 0.4) & (np.abs(scaling) <= 2.5)
        if previous is not None:
            allowed &= np.abs((angular - previous + 180) % 360 - 180) <= 45
        mapped = centered[None, :] * scaling[:, None] + order_mean[:, None]
        residuals = np.sqrt(np.mean(np.abs(orders - mapped) ** 2, axis=1))
        ranked = np.flatnonzero(allowed)[np.argsort(residuals[allowed], kind="stable")[:2]]
        for k in ranked:
            yield (
                float(residuals[k]), indices, orders[k], scaling[k], order_mean[k], source.mean()
            )


def _fit_profile(reference, candidates, previous, strong=None):
    if candidates is None or len(candidates) < 3 or len(candidates) > 8:
        return None, "occluded" if len(candidates or ()) < 3 else "ambiguous"
    ref = np.asarray(reference) @ np.array([1, 1j])
    points = np.asarray(candidates) @ np.array([1, 1j])
    strong = None if strong is None else np.asarray(strong).reshape(-1, 2) @ np.array([1, 1j])
    for count in range(min(len(ref), len(points)), 2, -1):
        matches = _template_matches(ref, points, count, previous, strong)
        solutions = sorted(matches, key=lambda x: x[0])
        if not solutions or solutions[0][0] > 2.0:
            continue
        error, slots, observed_values, factor, center, origin = solutions[0]
        margin = solutions[1][0] - error if len(solutions) > 1 else None
        if margin is not None and margin < 0.75:
            return None, "ambiguous"
        if strong is not None and np.isin(observed_values, strong).sum() < 4 <= len(strong):
            # Faint extras can complete a rotated alias at the expense of an
            # actual bright dot. Only a separate, unambiguous bright fit wins.
            strict = points[np.isin(points, strong)]
            bright_fit, _ = _fit_profile(
                reference, np.column_stack((strict.real, strict.imag)), None,
            )
            if (bright_fit is not None and sum(bright_fit["observed"]) >= 4
                    and (previous is None or abs(_angle(
                        bright_fit["angle_relative_to_anchor_deg"] - previous
                    )) <= 45)):
                return bright_fit, None
        projected = (ref - origin) * factor + center
        values = projected.copy()
        values[list(slots)] = observed_values
        observed = [i in slots for i in range(len(ref))]
        return {
            "status": "matched_full" if all(observed) else "matched_partial",
            "positions_px": np.column_stack((values.real, values.imag)).tolist(),
            "observed": observed,
            "marker_evidence": [
                "estimated" if not flag else
                "weak_observed" if strong is not None and val not in strong else
                "observed"
                for flag, val in zip(observed, values)
            ],
            "image_plane_center_px": [float(projected.mean().real), float(projected.mean().imag)],
            "angle_relative_to_anchor_deg": _angle(np.angle(factor, deg=True)),
            "match_residual_px": error,
            "match_margin_px": margin,
            "candidate_policy": "club_profile",
        }, None
    return None, "rejected"


def contact_marker_window(bracket):
    """Bounds shared by extraction and the contact-local marker readers."""
    return bracket[0] - 2, bracket[1] + 5


GEOMETRIC_REACQUISITION = "club_profile_geometric_reacquisition"
CONFLICTING_CONTINUITY = "conflicting_continuity"


def _match_with_continuity(reference, frame, hint, independent):
    if hint is None:
        return independent
    own_fit = independent[0]
    if (
        _full_observed_anchor(own_fit)
        and abs(_angle(own_fit["angle_relative_to_anchor_deg"] - hint)) > 45
    ):
        # Even a complete hint-constrained match can be an alias. A unique
        # independently observed full pattern can disagree with the old
        # angle, but it does not then establish motion across this boundary.
        return {**own_fit, "candidate_policy": GEOMETRIC_REACQUISITION}, None
    fit, status = _fit_profile(
        reference, frame["marker_candidates_px"], hint, frame.get("marker_strong_candidates_px"),
    )
    if (
        (own_fit or {}).get("status") == "matched_partial"
        and own_fit["marker_evidence"].count("observed") == sum(own_fit["observed"]) == 4
        and abs(_angle(own_fit["angle_relative_to_anchor_deg"] - hint)) > 45
        and (fit is None or fit["marker_evidence"].count("observed") < 4)
    ):
        # A previous angle must not reduce a unique four-dot observation to
        # a three-dot alias. This reacquires, not proves a continuous pose.
        return {**own_fit, "candidate_policy": GEOMETRIC_REACQUISITION}, None
    return fit, status


def _full_observed_anchor(fit):
    return fit is not None and fit["status"] == "matched_full" and all(
        value == "observed" for value in fit["marker_evidence"]
    )


def _detected_slots(fit):
    return {tuple(pixel): slot for slot, (pixel, observed) in enumerate(zip(
        fit["positions_px"], fit["observed"], strict=True,
    )) if observed}


def adjacent_delivery_numbers(left, right):
    """Check a native receipt pair, without assigning an exposure interval."""
    return all(
        isinstance(value, int) and not isinstance(value, bool) and value >= 0
        for value in (left, right)
    ) and right == left + 1


def _delivery_run_ids(frames, sequences, discontinuities):
    if not sequences and not discontinuities:
        return dict.fromkeys((frame["index"] for frame in frames), 0)
    runs = {}
    previous = -2
    run = 0
    for frame in frames:
        index = frame["index"]
        if (
            index != previous + 1 or index in discontinuities
            or not adjacent_delivery_numbers(sequences.get(previous), sequences.get(index))
        ):
            run += 1
        runs[index] = run
        previous = index
    return runs


def _contradicts_other_side(reference, frame, fit, independent_run, direction):
    """Only independent full observations in this run can veto an angle-resolved alias."""
    for distance in (1, 2):
        other, _ = independent_run.get(frame["index"] + direction * distance, (None, None))
        if not _full_observed_anchor(other):
            continue
        alternate, _ = _fit_profile(
            reference, frame["marker_candidates_px"], other["angle_relative_to_anchor_deg"],
            frame.get("marker_strong_candidates_px"),
        )
        if alternate is None:
            continue
        chosen, different = _detected_slots(fit), _detected_slots(alternate)
        if any(chosen[point] != different[point] for point in chosen.keys() & different.keys()):
            return True
    return False


def match_profile_window(
    frames, bracket, profile, *, delivery_sequences=None, delivery_discontinuities=(),
):
    """Find a bounded contact window; acquire from even a partial unique match."""
    reference = profile["reference_px"]
    first, last = contact_marker_window(bracket)
    nearby = [f for f in frames if first <= f["index"] <= last]
    runs = _delivery_run_ids(nearby, delivery_sequences or {}, delivery_discontinuities)
    independent = {
        f["index"]: _fit_profile(
            reference, f["marker_candidates_px"], None, f.get("marker_strong_candidates_px")
        )
        for f in nearby if not f.get("duplicate")
    }
    independent_by_run = {}
    for index, fit in independent.items():
        independent_by_run.setdefault(runs[index], {})[index] = fit
    anchors = [index for index, (fit, _status) in independent.items() if fit is not None]
    anchor = None
    if anchors:
        def anchor_rank(index):
            fit, _ = independent[index]
            measured = fit["marker_evidence"].count("observed")
            return -measured, -sum(fit["observed"]), abs(index - bracket[0])

        anchor = min(anchors, key=anchor_rank)
    result = {}
    for direction in (-1, 1):
        angle = None
        last_match = None
        for frame in nearby if direction == 1 else reversed(nearby):
            index = frame["index"]
            if anchor is not None and direction * (index - anchor) < 0:
                continue
            detail = {}
            if frame.get("duplicate"):
                fit, status = None, "duplicate"
            else:
                hint = (angle if last_match is not None and abs(index - last_match) <= 2
                        and runs[index] == runs[last_match] else None)
                fit, status = _match_with_continuity(reference, frame, hint, independent[index])
                if (
                    fit is not None and hint is not None
                    and independent[index][1] == "ambiguous"
                    and _contradicts_other_side(
                        reference, frame, fit, independent_by_run[runs[index]], direction,
                    )
                ):
                    fit, status = None, "ambiguous"
                    detail["marker_assignment_reason"] = CONFLICTING_CONTINUITY
            if fit is not None:
                angle, last_match = fit["angle_relative_to_anchor_deg"], index
            result[index] = {
                "index": index,
                **detail,
                **(fit if fit is not None else {
                    "status": status, "positions_px": [], "observed": [],
                    "image_plane_center_px": None, "angle_relative_to_anchor_deg": None,
                }),
            }
    return {
        "anchor_index": anchor,
        "angle_reference": "club_profile",
        "marker_count": len(reference),
        "marker_ids": [f"M{i+1}" for i in range(len(reference))],
        "club": profile["club"],
        "club_calibration_candidate": profile.get("calibration"),
        "frames": [result[index] for index in sorted(result)],
    }


def review_marker_reference(data):
    """Check only the supplied 2D reference scale and full/single-loss geometry."""
    width, height = data.get("width"), data.get("height")
    if any(type(size) is not int or not 1 <= size <= 16384 for size in (width, height)):
        raise ValueError("Reference image dimensions must be positive pixel counts")
    points = marker_profile(data, (width, height))["reference_px"]

    def status_for(visible):
        match, status = _fit_profile(points, visible, None, visible)
        return match["status"] if match is not None else status

    return {
        "full": status_for(points),
        "single_omissions": [
            {"missing_slot": index + 1, "status": status_for(points[:index] + points[index + 1:])}
            for index in range(len(points))
        ],
        "physically_validated": False,
    }
