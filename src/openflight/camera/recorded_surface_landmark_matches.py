"""Propose a fitting landmark from local raw texture; never create observations."""

from dataclasses import dataclass
from math import hypot

import cv2 as cv
import numpy as np

from .continuous_recording import read_payload
from .recorded_club_surface_review import FIT_IDS, suggest_named_club_face_views
from .recording_observations import decode_recorded_luma

# OpenCV's native functions are supplied by the existing optional camera extra.
# pylint: disable=no-member

_PATCH_RADIUS = 7
_SEARCH_RADIUS = 16
_MIN_SCORE = .90
_MIN_PEAK_MARGIN = .10
_MAX_REVERSE_ERROR_PX = 1.0


@dataclass(frozen=True)
class SurfaceLandmarkProposal:
    """An integer pixel to inspect, or an explicit reason not to propose."""

    pixel_xy: tuple[int, int] | None = None
    reason: str | None = None
    correlation: float | None = None


def _center(value):
    if (not isinstance(value, (tuple, list)) or len(value) != 2 or any(
        type(axis) not in (int, float) or not 0 <= axis < 8192 for axis in value
    )):
        raise ValueError("A proposal needs a finite, clicked image position")
    return tuple(round(axis) for axis in value)


def _patch(frame, center, radius):
    x, y = center
    height, width = frame.shape
    if not (radius <= x < width - radius and radius <= y < height - radius):
        return None
    return frame[y - radius:y + radius + 1, x - radius:x + radius + 1]


def _has_texture(patch):
    raster = patch.astype(np.float32)
    if raster.std() < 8:
        return False
    # Reject flat fields and nearly one-dimensional grooves/edges even when
    # their contrast is high. This is a local aperture check, not a dot fit.
    dy, dx = np.gradient(raster)
    weights = np.array([[np.mean(dx * dx), np.mean(dx * dy)],
                        [np.mean(dx * dy), np.mean(dy * dy)]])
    minimum, maximum = np.linalg.eigvalsh(weights)
    return minimum >= 6 and minimum >= .08 * maximum


def _best_patch(template, image, anchor):
    window = _patch(image, anchor, _PATCH_RADIUS + _SEARCH_RADIUS)
    if window is None:
        return SurfaceLandmarkProposal(reason="insufficient_neighborhood")
    response = cv.matchTemplate(window, template, cv.TM_CCOEFF_NORMED)
    if not np.all(np.isfinite(response)):
        return SurfaceLandmarkProposal(reason="unstable_patch_match")
    _, peak, _, (x, y) = cv.minMaxLoc(response)
    if peak < _MIN_SCORE:
        return SurfaceLandmarkProposal(reason="weak_patch_match")
    # Edge peaks may have a better unseen competitor just outside the search.
    if min(x, y) == 0 or max(x, y) == 2 * _SEARCH_RADIUS:
        return SurfaceLandmarkProposal(reason="match_at_search_limit")
    yy, xx = np.ogrid[:response.shape[0], :response.shape[1]]
    outside_peak = (xx - x) ** 2 + (yy - y) ** 2 > 3 ** 2
    if peak - float(np.max(response[outside_peak])) < _MIN_PEAK_MARGIN:
        return SurfaceLandmarkProposal(reason="ambiguous_patch_match")
    return SurfaceLandmarkProposal(
        (anchor[0] + x - _SEARCH_RADIUS, anchor[1] + y - _SEARCH_RADIUS),
        correlation=float(peak),
    )


def _confirm_reverse(source, target, anchor, proposal):
    matched = _patch(target, proposal.pixel_xy, _PATCH_RADIUS)
    if not _has_texture(matched):
        return SurfaceLandmarkProposal(reason="insufficient_target_texture")
    reverse = _best_patch(matched, source, anchor)
    if reverse.pixel_xy is None or hypot(
        reverse.pixel_xy[0] - anchor[0], reverse.pixel_xy[1] - anchor[1],
    ) > _MAX_REVERSE_ERROR_PX:
        return SurfaceLandmarkProposal(reason="no_consistent_reverse_match")
    return proposal


def propose_surface_fit_landmark(source, target, observed_px, *, target_role):
    """Check a nearby fit image without extrapolating across texture or frame roles."""
    if target_role != "fit_views":
        return SurfaceLandmarkProposal(reason="independent_view_no_proposals")
    if not all(
        isinstance(image, np.ndarray) and image.ndim == 2 and image.dtype == np.uint8
        for image in (source, target)
    ) or source.shape != target.shape:
        raise ValueError("Compare same-size original 8-bit luminance images")
    anchor = _center(observed_px)
    template = _patch(source, anchor, _PATCH_RADIUS)
    if template is None:
        return SurfaceLandmarkProposal(reason="insufficient_neighborhood")
    if not _has_texture(template):
        return SurfaceLandmarkProposal(reason="insufficient_source_texture")
    proposal = _best_patch(template, target, anchor)
    if proposal.pixel_xy is None:
        return proposal
    return _confirm_reverse(source, target, anchor, proposal)


def _frame_receipt(receipt, fitting):
    if not isinstance(receipt, dict) or set(receipt) != {"index", "frame_sha256"}:
        raise ValueError("Choose an original fitting frame receipt")
    index = receipt["index"]
    if (not isinstance(index, int) or isinstance(index, bool)
            or fitting.get(index) != receipt["frame_sha256"]):
        raise ValueError(
            "Both proposal frames must be original fitting views, not independent checks"
        )
    return index


def _source_points(data):
    if data.get("confirmed_source_observation") is not True:
        raise ValueError("Choose confirmed, manually observed surface fitting points")
    if "observed_points" in data:
        points = data["observed_points"]
        if (not isinstance(points, dict) or not 1 <= len(points) <= len(FIT_IDS)
                or set(points) - set(FIT_IDS) or "landmark_id" in data or "observed_px" in data):
            raise ValueError("Choose only confirmed physical fitting sample points")
        return points
    label = data.get("landmark_id")
    if label not in FIT_IDS:
        raise ValueError("Choose a confirmed, manually observed surface fitting point")
    return {label: data.get("observed_px")}


def _fit_proposal_response(images, points):
    matches = []
    for label, point in points.items():
        proposal = propose_surface_fit_landmark(*images, point, target_role="fit_views")
        matches.append({
            "landmark_id": label, "pixel_xy": proposal.pixel_xy,
            "reason": proposal.reason, "correlation": proposal.correlation,
        })
    # Closely spaced anchors must not silently become the same target point.
    targets = [row["pixel_xy"] for row in matches if row["pixel_xy"] is not None]
    for row in matches:
        pixel = row["pixel_xy"]
        if pixel is not None and targets.count(pixel) > 1:
            row.update(pixel_xy=None, reason="ambiguous_shared_patch", correlation=None)
    return matches


def review_recorded_surface_fit_proposal(stream, manifest, data):
    """Provide read-only proposals with explicit original fit-view provenance."""
    points = _source_points(data)
    if data.get("rigid_board_attachment_confirmed") is not True:
        raise ValueError("Confirm that the checkerboard and striking face moved together")
    plan = suggest_named_club_face_views(stream, manifest, data)
    fitting = {row["index"]: row["frame_sha256"] for row in plan["fit_views"]}
    anchor = _frame_receipt(data.get("source"), fitting)
    target = _frame_receipt(data.get("target"), fitting)
    if anchor == target:
        raise ValueError("Choose two distinct original fitting frames")
    entries = {row["index"]: row for row in manifest["frames"]}
    images = [decode_recorded_luma(read_payload(stream, entries[index]), manifest["mode"])
              for index in (anchor, target)]
    proposals = _fit_proposal_response(images, points)
    return {
        "schema": "openflight-recorded-surface-fit-proposal-v1",
        "recording_id": manifest["id"],
        "source": data["source"],
        "target": data["target"],
        **({"proposals": proposals} if "observed_points" in data else proposals[0]),
        "evidence_class": "suggested_correspondence_requires_review",
        "physically_validated": False,
        "observation_saved": False,
    }
