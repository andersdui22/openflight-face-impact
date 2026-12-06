"""Independent, local check for a stationary ball hidden by a brighter candidate."""

from math import ceil, hypot, pi

import numpy as np

from .recording_observations import _ball_candidates


def _address_reference(image, x, y, radius):
    # The existing contour detector accepts circles up to 1/4 of its field.
    # Retain this clearance without manufacturing padded edge data.
    extent = ceil(2.4 * radius)
    top, left = round(y) - extent, round(x) - extent
    bottom, right = top + 2 * extent + 1, left + 2 * extent + 1
    if top < 0 or left < 0 or bottom > image.shape[0] or right > image.shape[1]:
        return None
    ys, xs = np.ogrid[top:bottom, left:right]
    distances = (xs - x) ** 2 + (ys - y) ** 2
    crop = image[top:bottom, left:right]
    core = np.median(crop[distances < (0.65 * radius) ** 2])
    surround = np.median(crop[(distances > (1.15 * radius) ** 2) & (distances < (1.6 * radius) ** 2)])
    if core - surround < 20:
        return None
    return (slice(top, bottom), slice(left, right)), (x - left, y - top), round((core + surround) / 2)


def _matches_address(crop, center, radius, threshold):
    x, y = center
    return any(
        hypot(candidate["x"] - x, candidate["y"] - y) <= max(1.5, 0.22 * radius)
        and 0.82 <= candidate["radius"] / radius <= 1.18
        for candidate in _ball_candidates(crop, threshold, max(24, 0.36 * pi * radius ** 2))
    )


def stationary_ball_contradicts_departure(observations, report, shot, bracket):
    """Require the original stationary ball in both distinct putative departure frames."""
    if shot is None:
        return False
    before, after = bracket
    confirmed = shot["departure_confirmed_index"]
    x, y = shot["ball_lock_px"]
    radius = shot["ball_lock_radius_px"]
    if radius < 4 or confirmed <= after:
        return False
    outgoing = {
        row["index"]: row["ball"] for row in report["frames"]
        if row["index"] in (after, confirmed) and not row["duplicate"] and row["ball"] is not None
    }
    # Do not decide when the outgoing candidate's footprint still intersects
    # the original ball's rim or when either observation is unavailable.
    if len(outgoing) != 2 or any(
        hypot(ball["x"] - x, ball["y"] - y) < 1.25 * radius + ball["radius"]
        for ball in outgoing.values()
    ):
        return False
    images = {
        index: frame.image for index, frame, duplicate in observations
        if index in (before, after, confirmed) and not duplicate
    }
    if len(images) != 3 or (reference := _address_reference(images[before], x, y, radius)) is None:
        return False
    region, center, threshold = reference
    return all(_matches_address(images[index][region], center, radius, threshold) for index in (before, after, confirmed))
