"""Synthetic source meshes are development fixtures, not physical proof."""

from dataclasses import replace
from itertools import product

import numpy as np
import pytest

from openflight.camera.club_mesh_face_geometry import (
    MeasuredMeshSpan,
    MeshFaceAxes,
    estimate_mesh_face_geometry,
)
from openflight.camera.real_shot_metric import _sag

AXES = MeshFaceAxes((4, 2, 7), (4, 5, 7), (1, 2, 7), (4, 2, 11))
REFERENCE = MeasuredMeshSpan(((4, 2, 7), (4, 12, 7)), 20)
CHECK = MeasuredMeshSpan(((4, 2, 7), (-8, 2, 7)), 24)


def _model(rows):
    return [(4 - y / 2, 2 + x / 2, 7 + z / 2) for x, y, z in rows]


def _surface(radii, xs, ys):
    return _model([(x, y, _sag(np.array([x, y]), radii)[0] if radii is not None else 0)
                   for x, y in product(xs, ys)])


def _fit(fit, validation, **overrides):
    options = dict(axes=AXES, reference_span=REFERENCE, check_span=CHECK,
                   surface="curved", max_error_mm=.15) | overrides
    return estimate_mesh_face_geometry(fit, validation, **options)


@pytest.mark.parametrize("radii", [None, np.array([280., 178.])])
def test_synthetic_metric_geometry_with_independent_check(radii):
    fit = _surface(radii, [-35, -20, 0, 20, 35], [-19, -10, 0, 10, 19])
    validation = _surface(radii, [-29, -9, 9, 29], [-16, -5, 5, 16])
    candidate = _fit(fit, validation, surface="planar" if radii is None else "curved")
    assert candidate.mm_per_model_unit == 2 and candidate.scale_check_error_mm == 0
    assert candidate.held_out_max_error_mm < .001 and not candidate.physically_validated
    if radii is None:
        assert candidate.bulge_radius_mm is None and candidate.roll_radius_mm is None
    else:
        assert np.allclose([candidate.bulge_radius_mm, candidate.roll_radius_mm], radii, atol=.01)
    assert np.allclose(candidate.model_to_face_after_scaling.apply(np.array([[8, 4, 14]])), [[0, 0, 0]])


def test_refuses_missing_scale_agreement_orientation_and_separation():
    fit = _surface(None, [-25, -10, 10, 25], [-16, -5, 5, 16])
    validation = _surface(None, [-22, -9, 9, 22], [-13, 0, 13])
    with pytest.raises(ValueError, match="disagrees with model scale"):
        _fit(fit, validation, check_span=replace(CHECK, measured_mm=27))
    with pytest.raises(ValueError, match="different span"):
        _fit(fit, validation, check_span=REFERENCE)
    with pytest.raises(ValueError, match="outward"):
        _fit(fit, validation, axes=replace(AXES, outward_xyz=(4, 2, 3)))
    with pytest.raises(ValueError, match="must be distinct"):
        _fit(fit, [fit[0], *validation])


def test_plane_does_not_invent_radii_and_bad_held_out_errors_are_rejected():
    fit = _surface(None, [-25, -10, 10, 25], [-16, -5, 5, 16])
    validation = _surface(None, [-22, -9, 9, 22], [-13, 0, 13])
    with pytest.raises(ValueError, match="resolve both radii"):
        _fit(fit, validation)
    x, y, z = validation[0]
    validation[0] = (x, y, z + 1)
    with pytest.raises(ValueError, match="held-out"):
        _fit(fit, validation, surface="planar")
