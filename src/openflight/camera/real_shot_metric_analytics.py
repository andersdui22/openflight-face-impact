"""Full-archive summaries of separately labelled calibrated-input estimates."""

from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import chain, islice
from math import atan2, degrees, hypot, isfinite, sqrt
from re import fullmatch
from struct import pack

import numpy as np

from .real_shot_metric import _outline_vertices, _strictly_inside
from .real_shot_metric_history import METRIC_REVIEW_KIND, _digest

_COLS, _ROWS = 8, 6
_ORIGIN_RADII_MM = (5, 10, 15)
_MAX_REPORTED_GROUPS = 24
_MAX_REPORTED_SESSIONS = 24
_MAX_PLOTTED_ESTIMATES = 256
_GROUP_FIELDS = ("calibration_id", "club_model_id", "geometryRevision", "recording_source",
                 "hypothesis_method")
_SOURCES = ("native_camera_diagnostic", "synthetic_camera_setup_fixture")
_LIVE_METHOD = "automatic_optical_rim_and_approach_crossing"
_METHODS = ("bound_marker_and_silhouette_interpolation", "independent_3d_hypotheses", _LIVE_METHOD)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _sha(value):
    return isinstance(value, str) and fullmatch(r"[a-f0-9]{64}", value) is not None


def _number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and abs(value) <= 1e4 and isfinite(value))


def _position(impact):
    if not isinstance(impact, dict) or impact.get("physically_validated") is not False:
        return None
    x, y = impact.get("x_mm"), impact.get("y_mm")
    if not _number(x) or not _number(y):
        return None
    for axis, value in (("x_bounds_mm", x), ("y_bounds_mm", y)):
        bounds = impact.get(axis)
        if (not isinstance(bounds, list) or len(bounds) != 2 or not all(map(_number, bounds))
                or not bounds[0] <= value <= bounds[1]):
            return None
    return float(x), float(y)


def _identity(row):
    evidence = row.get("evidence", {})
    profile = evidence.get("profile")
    fields = tuple(evidence.get(key) for key in _GROUP_FIELDS)
    if (not isinstance(profile, dict) or profile.get("guest") is not False
            or not all(_text(profile.get(key)) for key in ("playerId", "clubId"))
            or not all(map(_text, fields)) or not _sha(evidence["geometryRevision"])):
        return None
    if (evidence["recording_source"] not in _SOURCES
            or evidence["hypothesis_method"] not in _METHODS):
        return None
    return (profile["playerId"], profile["clubId"], *fields)


def _frame_pair(row):
    hashes = row.get("provenance", {}).get("frame_sha256")
    if not isinstance(hashes, list) or len(hashes) != 2 or not all(map(_sha, hashes)):
        return None
    return tuple(hashes) if hashes[0] != hashes[1] else None


def _spread_geometry(xx, yy, xy):
    difference = hypot(xx - yy, 2 * xy)
    major, minor = (xx + yy + difference) * .5, (xx + yy - difference) * .5
    if major <= 0 or minor <= major * 1e-12:
        return None
    return {"semi_axes_mm": [sqrt(major), sqrt(minor)],
            "major_angle_deg": .5 * degrees(atan2(2 * xy, xx - yy))}


@dataclass
class _Moments:
    count: int = 0
    x: float = 0.
    y: float = 0.
    xx: float = 0.
    yy: float = 0.
    xy: float = 0.
    radial: float = 0.
    origin_bands: dict = field(default_factory=lambda: dict.fromkeys(_ORIGIN_RADII_MM, 0))

    def add(self, x, y):
        """One-pass Welford accumulator for population covariance."""
        self.count += 1
        dx, dy = x - self.x, y - self.y
        self.x += dx / self.count
        self.y += dy / self.count
        self.xx += dx * (x - self.x)
        self.yy += dy * (y - self.y)
        self.xy += dx * (y - self.y)
        radial = hypot(x, y)
        self.radial += radial
        for cutoff in _ORIGIN_RADII_MM:
            self.origin_bands[cutoff] += radial <= cutoff

    def report(self):
        """Return the public summary representation."""
        cov = None
        spread = ellipse = axis_std = None
        if self.count > 1:
            xx = max(0., self.xx) / self.count
            yy = max(0., self.yy) / self.count
            xy = self.xy / self.count
            cov = [[xx, xy], [xy, yy]]
            spread = sqrt(xx + yy)
            axis_std = [sqrt(xx), sqrt(yy)]
            ellipse = _spread_geometry(xx, yy, xy)
        return {"count": self.count, "mean_xy_mm": [self.x, self.y],
                "population_covariance_mm2": cov, "rms_spread_mm": spread,
                "mean_radial_distance_mm": self.radial / self.count,
                "counts_within_face_origin_mm": {
                    str(cutoff): count for cutoff, count in self.origin_bands.items()
                },
                "axis_population_std_mm": axis_std, "spread_ellipse": ellipse}


@dataclass
class _Group:
    identity: tuple
    outline: np.ndarray
    labels: dict
    points: list[list[float]] | None
    review_targets: list[dict] = field(default_factory=list)
    moments: _Moments = field(default_factory=_Moments)
    sessions: dict = field(default_factory=dict)
    session_bins: dict = field(default_factory=dict)
    frames: set = field(default_factory=set)
    histogram: np.ndarray = field(default_factory=lambda: np.zeros((_ROWS, _COLS), dtype=np.int64))
    low: np.ndarray = field(init=False)
    span: np.ndarray = field(init=False)

    def __post_init__(self):
        self.low = self.outline.min(axis=0)
        self.span = self.outline.max(axis=0) - self.low

    def add(self, session, frame_pair, point, review_target):
        """Record one distinct estimate for this geometry and expose session subsets."""
        if frame_pair in self.frames:
            return False
        self.frames.add(frame_pair)
        x, y = point
        self.moments.add(x, y)
        if self.points is not None and len(self.points) < _MAX_PLOTTED_ESTIMATES:
            self.points.append([x, y])
            if review_target is not None:
                self.review_targets.append(review_target)
        self.sessions.setdefault(session, _Moments()).add(x, y)
        u, v = (point - self.low) / self.span
        row = min(_ROWS - 1, int(v * _ROWS))
        col = min(_COLS - 1, int(u * _COLS))
        self.histogram[row, col] += 1
        if session not in self.session_bins and len(self.session_bins) < _MAX_REPORTED_SESSIONS:
            self.session_bins[session] = Counter()
        if session in self.session_bins:
            self.session_bins[session][row, col] += 1
        return True

    def report(self):
        """Return the public summary representation."""
        outline = self.outline.tolist()
        return {
            "group_id": _digest([self.identity, outline]),
            **dict(zip(("player_id", "club_id", *_GROUP_FIELDS), self.identity)),
            **self.labels,
            **self.moments.report(),
            "evidence_class": "calibrated_input_estimate",
            "physically_validated": False,
            "sessions": [
                {
                    "session_id": session,
                    **self.sessions[session].report(),
                    "counts_low_to_high_y": [
                        [bins[row, col] for col in range(_COLS)] for row in range(_ROWS)
                    ],
                }
                for session, bins in self.session_bins.items()
            ],
            "session_count": len(self.sessions),
            "sessions_truncated": len(self.sessions) > _MAX_REPORTED_SESSIONS,
            "outline_xy_mm": outline,
            "plotted_estimates": {
                "points_xy_mm_newest_saved_first": self.points,
                **({"review_targets": self.review_targets} if self.review_targets else {}),
                "limit": _MAX_PLOTTED_ESTIMATES,
                "truncated": self.moments.count > _MAX_PLOTTED_ESTIMATES,
            },
            "heatmap": {"columns": _COLS, "rows": _ROWS, "origin_xy_mm": self.low.tolist(),
                        "cell_size_xy_mm": (self.span / [_COLS, _ROWS]).tolist(),
                        "counts_low_to_high_y": self.histogram.tolist()},
        }


def _adjacent_bracket(bracket):
    if not isinstance(bracket, list) or len(bracket) != 2:
        return False
    return (all(isinstance(index, int) and not isinstance(index, bool) and index >= 0
                for index in bracket) and bracket[1] == bracket[0] + 1)


def _validate_outline(raw_vertices):
    outline = _outline_vertices(np.frombuffer(raw_vertices, dtype="<f8").reshape(-1, 2))
    if outline is None:
        return None
    outline.setflags(write=False)
    return outline, tuple(map(tuple, outline))


def _eligible_estimate(row, validate_outline):
    evidence = row["evidence"]
    identity = _identity(row)
    pair, point = _frame_pair(row), _position(evidence.get("impact"))
    if identity is None or pair is None or point is None:
        return None
    if not _text(evidence.get("session_id")) or not _adjacent_bracket(
        evidence.get("departure_bracket_indexes")
    ):
        return None
    vertices = evidence.get("outline_xy_mm")
    if (not isinstance(vertices, list) or not 3 <= len(vertices) <= 32
            or not all(isinstance(vertex, list) and len(vertex) == 2 and all(map(_number, vertex))
                       for vertex in vertices)):
        return None
    # Use exact binary vertices, including signed zero and order, rather than a
    # stored revision ID. The cache lives only for this archive read.
    checked = validate_outline(pack(f"<{2 * len(vertices)}d", *(value for vertex in vertices for value in vertex)))
    if checked is None or not _strictly_inside(checked[0], np.array(point)):
        return None
    return identity, pair, point, checked


def _live_estimate_row(row):
    source = row["evidence"]
    if source.get("measurement_status") == "withheld":
        # A confirmed departure can have no defensible impact estimate.
        # Include it in the denominator, never in the plotted cohort.
        return {"evidence": {"status": "insufficient_contact_evidence"}}
    metric = source.get("live_metric")
    if (not isinstance(metric, dict) or metric.get("hypothesis_method") != _LIVE_METHOD
            or source.get("measurement_status") != "calibrated_input_estimate"
            or source.get("physically_validated") is not False
            or metric.get("sensor_contact_time_known") is not False):
        return {"evidence": {}}
    provenance = row["provenance"]
    return {
        "evidence": {
            **metric, "session_id": source.get("session_id"),
            "profile": {"guest": False, "playerId": source.get("player_id"),
                        "clubId": source.get("club_id"),
                        "playerName": source.get("player_label") or source.get("player_id"),
                        "clubName": source.get("club_label")},
            "calibration_id": source.get("calibration_id"),
            "geometryRevision": metric.get("geometry_revision"),
            "recording_source": (
                "native_camera_diagnostic"
                if provenance.get("source") == "media_foundation_live"
                else provenance.get("source")
            ),
        },
        "provenance": {"frame_sha256": provenance.get("original_luma_sha256")},
        "review_target": {"session_id": source.get("session_id"), "shot_id": source.get("shot_id"),
                          "replay_recording_id": source.get("replay_recording_id")},
    }


def _live_archive_rows(archive, filters):
    for row in archive.iter_shots("real_live", filters=filters):
        yield _live_estimate_row(row)


def live_estimate_export_check():
    """Apply the same optical, pose and stored-frame eligibility as live statistics."""
    validate_outline = lru_cache(maxsize=64)(_validate_outline)

    def estimate(row):
        normalized = _live_estimate_row(row)
        evidence = normalized["evidence"]
        if (evidence.get("status") != "calibrated_input_estimate"
                or evidence.get("physically_validated") is not False
                or _eligible_estimate(normalized, validate_outline) is None):
            return None
        return normalized["evidence"]["impact"]

    return estimate


def metric_archive_analytics(archive, filters=None):
    """Use every filtered archive row, without admitting anything to physical statistics."""
    groups = {}
    validate_outline = lru_cache(maxsize=64)(_validate_outline)
    counts = {"records": 0, "withheld": 0, "ineligible": 0,
              "repeat_evidence": 0, "eligible_estimates": 0}
    rows = chain(archive.iter_shots(METRIC_REVIEW_KIND, filters=filters),
                 _live_archive_rows(archive, filters))
    for row in rows:
        counts["records"] += 1
        evidence = row["evidence"]
        if evidence.get("status") == "insufficient_contact_evidence":
            counts["withheld"] += 1
            continue
        if (evidence.get("status") != "calibrated_input_estimate"
                or evidence.get("physically_validated") is not False):
            counts["ineligible"] += 1
            continue
        candidate = _eligible_estimate(row, validate_outline)
        if candidate is None:
            counts["ineligible"] += 1
            continue
        identity, pair, point, (polygon, polygon_key) = candidate
        key = (identity, polygon_key)
        if key not in groups:
            profile = evidence["profile"]
            # Each compatibility group has exactly one method, so it only occurs
            # in one archive stream. Within each stream, saved order is newest first.
            points = [] if len(groups) < _MAX_REPORTED_GROUPS else None
            groups[key] = _Group(identity, polygon, {
                "player_name": profile.get("playerName"), "club_name": profile.get("clubName"),
            }, points)
        added = groups[key].add(evidence["session_id"], pair, point, row.get("review_target"))
        counts["eligible_estimates" if added else "repeat_evidence"] += 1

    return {
        "schema": "openflight-metric-analytics-v1",
        "scope": "all_matching_archive_rows",
        "physical_statistics": None,
        "physical_statistics_status": "no_physically_validated_admission_path",
        "counts": counts,
        "estimate_group_count": len(groups),
        "estimate_groups_truncated": len(groups) > _MAX_REPORTED_GROUPS,
        "report_caps": {"estimate_groups": _MAX_REPORTED_GROUPS,
                        "sessions_per_group": _MAX_REPORTED_SESSIONS},
        "estimate_groups": [
            group.report() for group in islice(groups.values(), _MAX_REPORTED_GROUPS)
        ],
    }
