"""Cautious diagnostics from a bounded collection of distinct preview frames."""

from collections import Counter
from hashlib import sha256

import cv2 as cv
import numpy as np

from .camera_preview_quality import (
    _lowered_marker_candidates,
    _matching_centroids,
    assess_camera_preview,
)
from .camera_preview_views import _edges, _face_outlines, _marker_components, _round_contours
from .real_shot_live_optical import MIN_OPTICAL_RIM_RADIUS_PX, live_optical_rim

# OpenCV members are supplied by the native extension.
# pylint: disable=no-member

MAX_PREVIEW_SAMPLES = 12
MIN_DISTINCT_FRAMES = 3
_MARKER_LUMA_CEILING = 250


def _validate(images):
    if not 1 <= len(images) <= MAX_PREVIEW_SAMPLES:
        raise ValueError(f"Select between one and {MAX_PREVIEW_SAMPLES} preview frames")
    shape = images[-1].shape
    if (len(shape) != 2 or min(shape) < 32 or images[-1].size > 1920 * 1080
            or any(image.shape != shape or image.dtype != np.uint8 for image in images)):
        raise ValueError("Quality review requires same-mode raw luma")
    distinct = {}
    for image in reversed(images):
        digest = sha256(image.tobytes()).digest()
        distinct.setdefault(digest, image)
    return list(reversed(distinct.values())), tuple(digest.hex() for digest in reversed(distinct))


def _noise_proxy(images):
    """Report only change in comparable flat midtone tiles, not sensor noise."""
    scores = []
    for before, after in zip(images, images[1:]):
        h, w = before.shape
        # Coarse spatial sampling makes a changing scene ineligible without optical flow.
        step = max(1, min(h, w) // 160)
        a, b = [image[::step, ::step].astype(np.int16) for image in (before, after)]
        delta = b - a
        if abs(np.median(delta)) > 2 or np.mean(np.abs(delta) > 12) > .08:
            continue
        stable = (a[1:-1, 1:-1] >= 16) & (a[1:-1, 1:-1] <= 240)
        for image in (a, b):
            center = image[1:-1, 1:-1]
            stable &= np.abs(center - image[:-2, 1:-1]) <= 4
            stable &= np.abs(center - image[2:, 1:-1]) <= 4
            stable &= np.abs(center - image[1:-1, :-2]) <= 4
            stable &= np.abs(center - image[1:-1, 2:]) <= 4
        if np.count_nonzero(stable) < max(100, stable.size // 10):
            continue
        scores.append(float(np.percentile(np.abs(delta[1:-1, 1:-1][stable]), 90)))
    return {"median_pair_p90_abs_delta_luma": round(float(np.median(scores)), 2),
            "eligible_pairs": len(scores)} if len(scores) >= 2 else None


def _radial_positions(ellipse):
    (cx, cy), diameters, angle = ellipse
    major, minor = np.asarray(diameters) / 2
    phi = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    r = np.linspace(-5, 5, 21)
    radians = np.deg2rad(angle)
    x = (major + r) * np.cos(phi[:, None])
    y = (minor + r) * np.sin(phi[:, None])
    return (cx + np.cos(radians) * x - np.sin(radians) * y,
            cy + np.sin(radians) * x + np.cos(radians) * y)


def _transition_width(samples):
    inner, outer = float(np.median(samples[:3])), float(np.median(samples[-3:]))
    if abs(inner - outer) < 24:
        return None
    curve = (samples - outer) / (inner - outer)
    if np.maximum(0, np.diff(curve)).sum() > .32:
        return None
    decreasing = np.minimum.accumulate(curve)
    if decreasing[0] < .9 or decreasing[-1] > .1:
        return None
    inner_px, outer_px = np.interp([.9, .1], decreasing[::-1], np.linspace(5, -5, 21))
    return float(outer_px - inner_px)


def _edge_spread(image, circles):
    if len(circles) != 1 or min(circles[0][1]) < 22:
        return None, False
    x, y = _radial_positions(circles[0])
    h, w = image.shape
    if x.min() < 1 or x.max() >= w - 1 or y.min() < 1 or y.max() >= h - 1:
        return None, False
    # Inspect original support, not the interpolated profiles in which
    # a bright clipped pixel can disappear into a darker average.
    ix, iy = np.floor(x).astype(np.intp), np.floor(y).astype(np.intp)
    ceiling = np.logical_or.reduce([
        image[iy + dy, ix + dx] >= _MARKER_LUMA_CEILING
        for dy in (0, 1) for dx in (0, 1)
    ]).any(axis=1)
    profiles = cv.remap(image, x.astype(np.float32), y.astype(np.float32), cv.INTER_LINEAR)
    widths = [
        width for profile in profiles[~ceiling]
        if (width := _transition_width(profile)) is not None
    ]
    too_many_clipped = np.count_nonzero(~ceiling) < 20
    return (float(np.median(widths)) if len(widths) >= 20 else None), too_many_clipped


def _frame_summary(image, options):
    circles = list(_round_contours(_edges(image, options.ball_edge)))
    try:
        markers = _marker_components(image, options.marker_level)
    except ValueError:
        markers = None
    circle = None
    if len(circles) == 1:
        center, diameters, _ = circles[0]
        circle = (*center, sum(diameters) / 4)
    spread, local_edge_ceiling = _edge_spread(image, circles)
    return {
        "circle": circle,
        "dark": np.mean(image < 16) >= .75,
        "near_ceiling": np.mean(image >= 250) >= .05,
        "unique_round_contour": len(circles) == 1,
        "round_count": len(circles),
        "marker_count": None if markers is None else len(markers),
        "near_ceiling_marker_count": None if markers is None else sum(
            point.peak_luma >= _MARKER_LUMA_CEILING for point in markers
        ),
        "marker_contrasts": [point.local_contrast for point in markers or ()],
        "face_outline": next(_face_outlines(image, options.face_edge), None) is not None,
        "spread": spread,
        "round_edge_ceiling": local_edge_ceiling,
    }


def _persistent_hint(images, options, counts):
    observations = [
        result for image, count in zip(images, counts, strict=True)
        if (result := _lowered_marker_candidates(image, options, count)) is not None
    ]
    need = max(MIN_DISTINCT_FRAMES, len(images) - 1)
    # This holds the scene fixed for a preview recommendation, not marker tracking.
    # The same count is insufficient if one spot keeps moving across the frame.
    for reference in observations:
        if sum(_matching_centroids(reference, row) for row in observations) >= need:
            return {"marker_level": options.marker_level - 20}
    return {}

def _ball_preview_hint(images, options, measures):
    """Propose a display threshold only for a repeated stationary-looking shape."""
    lowered = options.ball_edge - 20
    if (lowered < 10 or any(row["round_count"] > 1 for row in measures)
            or sum(row["unique_round_contour"] for row in measures) >= len(images) / 2):
        return {}
    candidates = []
    for image in images:
        circles = list(_round_contours(_edges(image, lowered)))
        if len(circles) > 1:
            return {}
        if circles:
            center, diameters, _ = circles[0]
            candidates.append((*center, sum(diameters) / 4))
    if len(candidates) < max(3, len(images) - 1):
        return {}
    stacked = np.array(candidates)
    reference = np.median(stacked, axis=0)
    if reference[2] < 8 or np.any(np.linalg.norm(stacked - reference, axis=1) > max(2, reference[2] * .1)):
        return {}
    return {"ball_edge": lowered}


def _round_candidate_size(measures):
    candidates = [row["circle"] for row in measures if row["circle"] is not None]
    if (len(candidates) < max(MIN_DISTINCT_FRAMES, len(measures) - 1)
            or any(row["round_count"] > 1 for row in measures)):
        return None
    stacked = np.asarray(candidates)
    median = np.median(stacked, axis=0)
    if np.any(np.linalg.norm(stacked - median, axis=1) > max(2, median[2] * .10)):
        return None
    lo, hi = float(stacked[:, 2].min()), float(stacked[:, 2].max())
    enough = ("below" if hi < MIN_OPTICAL_RIM_RADIUS_PX else
              "at_or_above" if lo >= MIN_OPTICAL_RIM_RADIUS_PX else "mixed")
    return {
        "observations": len(candidates),
        "median_radius_px": round(float(median[2]), 2),
        "min_radius_px": round(lo, 2),
        "max_radius_px": round(hi, 2),
        "live_rim_minimum_radius_px": MIN_OPTICAL_RIM_RADIUS_PX,
        "relative_to_minimum": enough,
    }


def _optical_rim_precheck(distinct, measures, size):
    if size is None:
        return {"status": "no_stable_unique_candidate", "tested": 0}
    if size["relative_to_minimum"] != "at_or_above":
        return {"status": "size_not_consistently_supported", "tested": 0}
    tested = supported = 0
    failed = Counter()
    for image, row in zip(distinct, measures):
        circle = row["circle"]
        if circle is None:
            continue
        x, y, _ = circle
        tested += 1
        try:
            live_optical_rim(image, {"x": x, "y": y}, size["median_radius_px"])
        except (ValueError, cv.error) as error:
            reason = str(error) if isinstance(error, ValueError) else "Optical edge fit unavailable"
            failed[reason] += 1
        else:
            supported += 1
    return {
        "status": "tested", "tested": tested, "supported": supported,
        "failure_reasons": [
            {"message": message, "frames": count}
            for message, count in sorted(failed.items(), key=lambda item: (-item[1], item[0]))
        ],
    }


def _sequence_report(distinct, sampled, options):
    eligible = len(distinct) >= MIN_DISTINCT_FRAMES
    measures = [_frame_summary(image, options) for image in distinct] if eligible else []
    contrasts = [contrast for row in measures for contrast in row["marker_contrasts"]]
    marker_contrast = round(float(np.median(contrasts)), 2) if contrasts else None
    widths = [row["spread"] for row in measures if row["spread"] is not None]

    def count_frames(key):
        return sum(bool(row[key]) for row in measures) if eligible else None

    size = _round_candidate_size(measures)
    report = {
        "status": "diagnostic" if eligible else "insufficient_distinct_frames",
        "sampled_frames": sampled, "unique_frames": len(distinct),
        "repeated_sampled_frames": sampled - len(distinct),
        "dark_frame_count": count_frames("dark"),
        "near_ceiling_frame_count": count_frames("near_ceiling"),
        "local_round_edge_ceiling_frames": count_frames("round_edge_ceiling"),
        "unique_round_contour_frames": count_frames("unique_round_contour"),
        "stationary_round_candidate_size": size,
        "optical_rim_precheck": _optical_rim_precheck(distinct, measures, size) if eligible else None,
        "marker_candidate_counts": [row["marker_count"] for row in measures],
        "near_ceiling_marker_candidate_counts": [
            row["near_ceiling_marker_count"] for row in measures
        ],
        "marker_candidate_luma_ceiling": _MARKER_LUMA_CEILING,
        "marker_local_contrast_median": marker_contrast,
        "face_outline_candidate_frames": count_frames("face_outline"),
        "temporal_noise_proxy": _noise_proxy(distinct) if eligible else None,
        "edge_spread_proxy": {"median_transition_px": round(float(np.median(widths)), 2),
                              "eligible_frames": len(widths)} if len(widths) >= 2 else None,
    }


    return report, measures


def _quality_notes(sequence, proposed):
    count = sequence["unique_frames"]
    if sequence["status"] != "diagnostic":
        return ["Insufficient independent images. Wait for at least three distinct preview frames."]
    notes = []
    if sequence["dark_frame_count"] >= .75 * count:
        # A bright component may occupy almost none of the raster. Do not
        # recommend global brightening just because the wide field is dark.
        ceiling_frames = sum(
            total is not None and near is not None and 3 <= total <= 2 * near
            for total, near in zip(sequence["marker_candidate_counts"],
                                   sequence["near_ceiling_marker_candidate_counts"], strict=True)
        )
        if ceiling_frames >= max(MIN_DISTINCT_FRAMES, (count + 1) // 2):
            notes.append(
                "Most of the image is dark while many marker candidates are near the raw luma "
                "ceiling. Keep the short-exposure profile. Compare a different IR light angle or "
                "diffuse fill toward the ball without brightening the dots. Recheck both the ball "
                "rim and marker peaks."
            )
        else:
            notes.append(
                "Across most sampled frames the scene is dark. First compare added continuous "
                "light or a different light angle while retaining the working short-exposure IR "
                "profile."
            )
    if sequence["near_ceiling_frame_count"] >= .5 * count:
        notes.append(
            "Many frames have extensive near-ceiling luma. Compare reduced light or gain before "
            "raising brightness. The driver clipping point is not measured by this preview."
        )
    if sequence["local_round_edge_ceiling_frames"] >= .5 * count:
        notes.append(
            "The round candidate is locally near the luma ceiling. Compare a different light angle "
            "or lower illumination at the ball before relying on its edge-spread proxy."
        )
    if sequence["unique_round_contour_frames"] < .5 * count:
        notes.append(
            "The preview rarely shows one closed round contour. Check lighting and the ball mask."
        )
    if "marker_level" in proposed:
        notes.append(
            "A lower threshold preserved four or five candidates at the same locations. Preview it only."
        )
    if "ball_edge" in proposed:
        notes.append("A lower ball-edge threshold repeatedly showed one stable round candidate. Compare the preview mask.")
    return notes


def assess_preview_sequence(
    images, options, *, host_fps=None, nominal_fps=None, payload_window=None,
):
    """Keep the one-frame review compatible and never infer physical camera measurements."""
    distinct, digests = _validate(images)
    result = assess_camera_preview(
        images[-1], options, host_fps=host_fps, nominal_fps=nominal_fps,
        payload_window=payload_window, suggest_marker_level=False,
    )
    sequence, measures = _sequence_report(distinct, len(images), options)
    repeated_kind = None
    if len(images) > 1 and len(distinct) == 1:
        repeated_kind = "uniform" if result["luma"]["uniform_code"] is not None else "structured"
    sequence["repeated_luma_kind"] = repeated_kind
    sequence["distinct_luma_sha256"] = digests
    proposed = {}
    if sequence["status"] == "diagnostic":
        proposed = _persistent_hint(distinct, options, sequence["marker_candidate_counts"])
        proposed.update(_ball_preview_hint(distinct, options, measures))
    return {
        **result, "source": "recent_raw_preview_frames", "sequence": sequence,
        "sequence_suggestions": _quality_notes(sequence, proposed), "preview_suggestions": proposed,
        "limitations": (
            "Candidates are not object identities. Temporal luma variation may include scene "
            "changes and driver processing. Edge spread may reflect lighting, focus, motion, and "
            "processing. It cannot establish exposure duration, motion blur, cadence, or impact."
        ),
    }
