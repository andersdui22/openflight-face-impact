"""Observation-bounded face axes, metric scale and two-radius mesh candidates."""

from dataclasses import dataclass
from math import dist

import numpy as np
from scipy.optimize import least_squares

from .real_shot_metric import _sag
from .rigid_frame import RigidFrameTransform


@dataclass(frozen=True)
class MeasuredMeshSpan:
    """A specifically identified source span and an independent physical length."""

    endpoints: tuple[tuple[float, float, float], tuple[float, float, float]]
    measured_mm: float


@dataclass(frozen=True)
class MeshFaceAxes:
    """Anatomical axis picks from the model with optional physical club hand."""

    origin_xyz: tuple[float, float, float]
    toe_xyz: tuple[float, float, float]
    crown_xyz: tuple[float, float, float]
    outward_xyz: tuple[float, float, float]
    face_handedness: str | None = None


@dataclass(frozen=True)
class MeshFaceCandidate:
    model_to_face_after_scaling: RigidFrameTransform
    mm_per_model_unit: float
    scale_check_error_mm: float
    fit_rms_mm: float
    held_out_max_error_mm: float
    surface: str
    bulge_radius_mm: float | None = None
    roll_radius_mm: float | None = None
    physically_validated: bool = False


def _points(values, count, label):
    points = np.asarray(values)
    if (points.ndim != 2 or points.shape[1:] != (3,) or not count[0] <= len(points) <= count[1]
            or points.dtype.kind not in "iuf" or not np.isfinite(points).all()):
        raise ValueError(f"{label} needs finite XYZ coordinates")
    points = points.astype(float)
    if np.max(np.abs(points)) > 1e9:
        raise ValueError(f"{label} coordinates exceed the supported model range")
    if len(np.unique(points, axis=0)) != len(points):
        raise ValueError(f"{label} contains repeated points")
    return points


def _positive(value, label):
    if (not isinstance(value, (int, float, np.integer, np.floating))
            or isinstance(value, (bool, np.bool_)) or not np.isfinite(value) or value <= 0):
        raise ValueError(f"{label} must be finite and positive")
    return float(value)


def _distance(span):
    if not isinstance(span, MeasuredMeshSpan):
        raise ValueError("Measured reference and check spans are required")
    ends = _points(span.endpoints, (2, 2), "scale span")
    return ends, dist(*ends), _positive(span.measured_mm, "measured mm")


def check_measured_mesh_scale(
    reference: MeasuredMeshSpan, check: MeasuredMeshSpan, *, max_error_mm: float
) -> tuple[float, float]:
    """Review entered spans using the same error rule as the mesh face fit."""
    limit = _positive(max_error_mm, "error budget")
    ref_ends, ref_dist, ref_mm = _distance(reference)
    check_ends, check_dist, check_mm = _distance(check)
    if all(any(np.array_equal(end, ref) for ref in ref_ends) for end in check_ends):
        raise ValueError("The check span must be independently measured on a different span")
    factor = ref_mm / ref_dist
    error = abs(factor * check_dist - check_mm)
    if not np.isfinite(factor) or factor <= 0 or not np.isfinite(error) or error > limit:
        raise ValueError("Independent measured span disagrees with model scale")
    return factor, error


def _direction(vector):
    length = np.linalg.norm(vector)
    if length <= 1e-8:
        raise ValueError("Choose distinct face direction points")
    return vector / length


def _face_transform(axes, scale):
    if not isinstance(axes, MeshFaceAxes):
        raise ValueError("Face origin, toe, crown and outward must be explicitly identified")
    origin, toe, crown, outward = scale * _points(
        [axes.origin_xyz, axes.toe_xyz, axes.crown_xyz, axes.outward_xyz], (4, 4), "face axes",
    )
    if axes.face_handedness not in (None, "left", "right"):
        raise ValueError("Choose left or right physical club handedness")
    # Proper X points toward the heel on a right-hand club to preserve top and outward.
    x = _direction(toe - origin) * (-1 if axes.face_handedness == "right" else 1)
    y_raw = _direction(crown - origin)
    if abs(float(x @ y_raw)) > .5:
        raise ValueError("Toe and crown directions do not constrain separate face axes")
    y = _direction(y_raw - (y_raw @ x) * x)
    z = np.cross(x, y)
    if float(_direction(outward - origin) @ z) < .7:
        raise ValueError("Confirmed outward direction disagrees with the right-handed face axes")
    rotation = np.stack((x, y, z))
    return RigidFrameTransform(rotation, -rotation @ origin)


def _xy_coverage(points):
    xy = points[:, :2]
    values = np.linalg.svd(xy - xy.mean(axis=0), compute_uv=False)
    if values[1] < max(1.0, values[0] * .10):
        raise ValueError("Surface observations need coverage in both face directions")


def _fit_radii(fit, validation, limit):
    fit_xy = fit[:, :2]
    extent = np.max(np.abs(fit_xy), axis=0)
    # Start near the center with the second-order sag model, then evaluate the exact registered surface.
    design = fit_xy ** 2 / 2
    leverage = np.linalg.svd(design, compute_uv=False)
    if leverage[1] < leverage[0] * .05:
        raise ValueError("The observed surface cannot distinguish bulge from roll")
    initial = np.linalg.lstsq(design, -fit[:, 2], rcond=None)[0]
    radius_extent = np.maximum(extent, np.max(np.abs(validation[:, :2]), axis=0))
    upper = .97 / radius_extent
    best = least_squares(
        lambda curvatures: _residuals(fit, 1.0 / curvatures),
        np.clip(initial, 1e-8, upper * .95),
        bounds=(np.full(2, 1e-9), upper),
        max_nfev=40,
    )
    radii = 1.0 / best.x
    if not best.success or any(abs(_sag(np.asarray(p), radii)[0]) <= limit for p in ([extent[0], 0], [0, extent[1]])):
        raise ValueError("The surface does not resolve both radii beyond the residual tolerance")
    return radii


def _residuals(points, radii=None):
    if radii is None:
        return points[:, 2]
    return np.array([z - _sag(np.array([x, y]), radii)[0] for x, y, z in points])


def estimate_mesh_face_geometry(
    fit_points, held_out_points, *, axes, reference_span, check_span, surface, max_error_mm
):  # pylint: disable=too-many-arguments
    """Candidate from selected mesh surfaces, never a calibrated live model."""
    limit = _positive(max_error_mm, "error budget")
    if surface not in ("planar", "curved"):
        raise ValueError("Choose planar or a two-radius curved model explicitly")
    fit = _points(fit_points, (8, 256), "fit")
    validation = _points(held_out_points, (4, 256), "held-out")
    if set(map(tuple, fit)) & set(map(tuple, validation)):
        raise ValueError("Fit and held-out surface points must be distinct")
    scale, scale_error = check_measured_mesh_scale(reference_span, check_span, max_error_mm=limit)
    transform = _face_transform(axes, scale)
    fit, validation = [transform.apply(group * scale) for group in (fit, validation)]
    for group in (fit, validation):
        _xy_coverage(group)
    radii = _fit_radii(fit, validation, limit) if surface == "curved" else None
    rms = float(np.sqrt(np.mean(_residuals(fit, radii) ** 2)))
    error = float(np.max(np.abs(_residuals(validation, radii))))
    if rms > limit or error > limit:
        raise ValueError("Mesh surface disagrees with the separately held-out model points")
    return MeshFaceCandidate(
        transform, scale, scale_error, rms, error, surface,
        *(map(float, radii) if radii is not None else (None, None)),
    )
