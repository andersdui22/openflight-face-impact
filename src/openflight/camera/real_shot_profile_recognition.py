"""Conservatively identify a saved club from a steady 2D reference constellation."""

from collections.abc import Mapping, Sequence

import numpy as np

from .real_shot_marker_profile import _template_matches


def _constellation(points):
    try:
        xy = np.asarray(points)
    except (ValueError, TypeError):
        return None
    if xy.shape not in {(4, 2), (5, 2)} or xy.dtype.kind not in "iuf":
        return None
    xy = xy.astype(float)
    if not np.isfinite(xy).all() or np.any(xy < 0) or np.any(xy > 8192):
        return None
    separations = np.linalg.norm(xy[:, None] - xy, axis=2)[np.triu_indices(len(xy), 1)]
    spread = np.linalg.svd(xy - xy.mean(axis=0), compute_uv=False)
    if min(separations) < 4 or spread[-1] < 4:
        return None
    return xy[:, 0] + 1j * xy[:, 1]


def recognize_profile(points_px, profiles):
    """Return one profile index when the same-count 2D match is distinctive.

    Caller filters profiles by player, camera and native mode first. This
    matches a steady reference, not a shot or physical club identity. A
    five-dot profile with a hidden dot cannot win a four-dot comparison, but
    it can make that comparison ambiguous.
    """
    observed = _constellation(points_px)
    if observed is None or not isinstance(profiles, Sequence) or len(profiles) > 256:
        return None
    scores = []
    for index, profile in enumerate(profiles):
        if not isinstance(profile, Mapping):
            continue
        reference = _constellation(profile.get("reference_px"))
        if reference is None or len(reference) < len(observed):
            continue
        matches = _template_matches(reference, observed, len(observed), None, None)
        error = min((score[0] for score in matches), default=None)
        if error is not None:
            scores.append((error, index, len(reference) == len(observed)))
    if not scores:
        return None
    scores.sort()
    rms, selected, full_reference = scores[0]
    margin = scores[1][0] - rms if len(scores) > 1 else None
    if not full_reference or rms > 1.5 or (margin is not None and margin < 1.0):
        return None
    return {"profile_index": selected, "rms_px": rms, "margin_px": margin}
