"""Fit a review-only curved tangent without mistaking toe/top chords for axes."""

import numpy as np
from scipy.optimize import least_squares

from .club_mesh_face_geometry import _residuals
from .real_shot_metric import _sag
from .rigid_frame import RigidFrameTransform

# Reuse the same sag residual as the reviewed Studio surface.
# pylint: disable=protected-access

_MAX_TILT_COMPONENT = 0.25


def _rotation(base, tilt):
    normal = base.T @ np.array([tilt[0], tilt[1], 1.0])
    normal /= np.linalg.norm(normal)
    x = base[0] - (base[0] @ normal) * normal
    x /= np.linalg.norm(x)
    return np.stack((x, np.cross(normal, x), normal))


def _initial_fit(local):
    xy = local[:, :2]
    extents = np.max(np.abs(xy), axis=0)
    if np.min(extents) <= 1 or (
        np.min(xy, axis=0) >= -1
    ).any() or (np.max(xy, axis=0) <= 1).any():
        raise ValueError("Curved surface fit needs observations on both sides of both face axes")
    unit = xy / extents
    design = np.column_stack((unit, unit ** 2))
    singular = np.linalg.svd(design, compute_uv=False)
    if singular[-1] < .05 * singular[0]:
        raise ValueError("The observations cannot distinguish tilt, bulge and roll")
    slope_and_sag = np.linalg.lstsq(design, local[:, 2], rcond=None)[0]
    return np.r_[-slope_and_sag[:2] / extents, -2 * slope_and_sag[2:] / extents ** 2]


def fit_reviewed_curved_tangent(initial: RigidFrameTransform, fit, *, residual_limit_mm):
    """Use only the fit points, never held-out evidence, to refine the signed axis frame."""
    center = initial.inverse().translation_mm
    relative = np.asarray(fit) - center
    initial_parameters = _initial_fit(initial.apply(fit))
    extent = float(np.max(np.linalg.norm(relative, axis=1)))
    # A rotation cannot increase this physical radial bound, so every fit
    # sample stays inside the domain of every candidate playing-face radius.
    max_curvature = .95 / extent
    limits = np.array([_MAX_TILT_COMPONENT, _MAX_TILT_COMPONENT, max_curvature, max_curvature])
    lower = np.array([-limits[0], -limits[1], 1e-8, 1e-8])

    def residual(parameters):
        frame = _rotation(initial.rotation, parameters[:2])
        return _residuals(relative @ frame.T, 1 / parameters[2:])

    solution = least_squares(
        residual, np.clip(initial_parameters, lower + 1e-9, limits - 1e-9),
        bounds=(lower, limits), x_scale="jac", max_nfev=90,
    )
    if not solution.success or np.any(np.abs(solution.x[:2]) >= _MAX_TILT_COMPONENT * .99):
        raise ValueError("Curved tangent is unresolved in the confirmed face direction")
    axes = _rotation(initial.rotation, solution.x[:2])
    transform = RigidFrameTransform(axes, -axes @ center)
    radii = 1 / solution.x[2:]
    reaches = np.max(np.abs(transform.apply(fit)[:, :2]), axis=0)
    for point in (np.array([reaches[0], 0]), np.array([0, reaches[1]])):
        if abs(_sag(point, radii)[0]) <= residual_limit_mm:
            raise ValueError("Cannot resolve both radii beyond the residual tolerance")
    return transform, radii
