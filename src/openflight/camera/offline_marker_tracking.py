"""Bounded 2D fiducial association for diagnostic replay."""
from dataclasses import asdict, dataclass
from hashlib import sha256
from itertools import combinations, permutations
import json

import numpy as np


VERSION = "offline-marker-tracking-2"
LABELS = ("P1", "P2", "P3", "P4")


@dataclass(frozen=True)
class TrackingConfig:
    residual_px: float = 1.5
    ambiguity_margin_px: float = 0.75
    step_px: float = 35.0
    max_missing: int = 3

    def __post_init__(self):
        tolerances = (self.residual_px, self.ambiguity_margin_px, self.step_px)
        if not all(np.isfinite(value) and value > 0 for value in tolerances):
            raise ValueError("tracking tolerances must be finite and positive")
        if type(self.max_missing) is not int or not 1 <= self.max_missing <= 10:
            raise ValueError("max_missing must be in 1..10")


def reference_geometry(document, image_bytes):
    """Validate an explicit image reference and return its provenance."""
    if not image_bytes:
        raise ValueError("marker reference image is empty")
    image_hash = sha256(image_bytes).hexdigest()
    if (document.get("schema_version") != 1
            or document.get("coordinate_system") != "image_pixels_xy"
            or document.get("reference_image_sha256") != image_hash
            or document.get("evidence_class") not in {"synthetic", "verified_image_reference"}
            or not isinstance(document.get("revision"), str) or not document["revision"].strip()
            or not isinstance(document.get("provenance"), str) or not document["provenance"].strip()):
        raise ValueError("invalid marker reference metadata or image checksum")
    coordinates = document.get("markers", {})
    if set(coordinates) != set(LABELS):
        raise ValueError("reference requires exactly P1–P4")
    points = np.asarray([coordinates[label] for label in LABELS], dtype=float)
    if (points.shape != (4, 2) or not np.isfinite(points).all()
            or len(np.unique(points, axis=0)) != 4
            or np.linalg.matrix_rank(points - points.mean(axis=0)) != 2):
        raise ValueError("invalid marker reference geometry")
    metadata = dict(document)
    metadata["sha256"] = sha256(json.dumps(document, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return points, metadata


def _fit(source, target, geometry):
    """Fit an orientation-preserving 2D similarity in complex coordinates."""
    centered = source - source.mean()
    denominator = np.vdot(centered, centered).real
    if denominator <= 0:
        return None
    scale_rotation = np.vdot(centered, target - target.mean()) / denominator
    if not 0.4 <= abs(scale_rotation) <= 2.5:
        return None
    mapped = (geometry - source.mean()) * scale_rotation + target.mean()
    return mapped


class MarkerTracker:
    """Track four image features with explicit uncertainty and bounded gaps."""

    def __init__(self, config=None, reference=None):
        self.config = config or TrackingConfig()
        self.reference = reference[1] if reference else None
        self.geometry = self._complex(reference[0]) if reference else None
        self.last = None
        self.missing = 0
        self.generation = 0
        self.observation = 0

    @staticmethod
    def _complex(points):
        points = np.asarray(points, dtype=float).reshape(-1, 2)
        return points[:, 0] + 1j * points[:, 1]

    def _result(self, status, points=None, assignment=None, residual=None, margin=None):
        tracks = []
        if self.geometry is not None:
            assigned = assignment or {}
            for index in range(4):
                observed = assigned.get(index)
                estimate = points[index] if points is not None else None
                if observed is not None:
                    state, position = status, observed
                elif estimate is not None:
                    state = "predicted" if status == "missing" else "occluded"
                    position = estimate
                else:
                    state, position = status, None
                tracks.append({
                    "id": LABELS[index] if self.reference else f"T{self.generation}.{index + 1}",
                    "state": state,
                    "observed": observed is not None,
                    "position_px": [float(position.real), float(position.imag)] if position is not None else None,
                })
        return {"status": status, "tracks": tracks, "residual_px": residual, "margin_px": margin}

    def _gap(self, status):
        self.missing += 1
        if self.missing > self.config.max_missing:
            self.last = None
            if self.reference is None:
                self.geometry = None
        estimate = self.last if status in {"missing", "occluded"} else None
        return self._result(status, estimate)

    def update(self, candidates, *, duplicate=False, sequence_delta=None):
        if sequence_delta is not None and sequence_delta != 1:
            self.last = None
            self.missing = 0
            if self.reference is None:
                self.geometry = None
            return self._result("rejected")
        if duplicate:
            return self._result("duplicate")
        if candidates is None:
            return self._gap("ambiguous")
        points = self._complex(candidates)
        if not np.isfinite(points).all() or len(points) > 4:
            return self._gap("ambiguous")
        if len(points) < (3 if self.last is not None else 4):
            continuous = self.last is not None and self.missing == 0
            result = self._gap("occluded" if len(points) else "missing")
            if len(points) >= 2 or (len(points) == 1 and continuous):
                self.observation += 1
                result["tracks"].extend({
                    "id": f"U{self.observation}.{index + 1}", "state": "tentative",
                    "observed": True, "position_px": [float(point.real), float(point.imag)],
                } for index, point in enumerate(points))
            return result
        if self.geometry is None:
            if len(set(points)) != 4 or np.linalg.matrix_rank(np.column_stack((points.real, points.imag)) -
                                                             [points.real.mean(), points.imag.mean()]) != 2:
                return self._gap("rejected")
            self.generation += 1
            self.geometry = self.last = points
            self.missing = 0
            return self._result("observed", points, dict(enumerate(points)))

        ranked = []
        for indices in combinations(range(4), len(points)):
            for ordering in permutations(points):
                observed = np.asarray(ordering)
                mapped = _fit(self.geometry[list(indices)], observed, self.geometry)
                if mapped is None:
                    continue
                residual = float(np.sqrt(np.mean(abs(mapped[list(indices)] - observed) ** 2)))
                if self.last is not None:
                    motion = max(abs(mapped - self.last))
                    extent = max(abs(self.geometry - self.geometry.mean()))
                    if motion > max(self.config.step_px, 4 * extent) * (1 + self.missing):
                        continue
                ranked.append((residual, mapped, dict(zip(indices, observed))))
        ranked.sort(key=lambda hypothesis: hypothesis[0])
        if not ranked or ranked[0][0] > self.config.residual_px:
            return self._gap("rejected")
        residual, mapped, assignment = ranked[0]
        margin = ranked[1][0] - residual if len(ranked) > 1 else None
        if margin is not None and margin < self.config.ambiguity_margin_px:
            result = self._gap("ambiguous")
            return {**result, "residual_px": residual, "margin_px": margin}
        status = "reacquired" if self.missing or (self.last is None and self.reference) else "observed"
        self.last = mapped
        self.missing = 0
        return self._result(status, mapped, assignment, residual, margin)

    def metadata(self):
        return {"version": VERSION, "configuration": asdict(self.config), "reference": self.reference}
