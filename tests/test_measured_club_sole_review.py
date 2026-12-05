"""No-scan sole geometry stays distinct from a visual mesh or fitted surface."""

from dataclasses import replace

import numpy as np
import pytest

from openflight.camera.measured_club_sole_review import (
    MeasuredSolePoint,
    MeasuredSoleProtocol,
    review_measured_club_sole,
)

_PROTOCOL = MeasuredSoleProtocol("measured face", "primary survey", "repeat survey", .25, True)
_POINTS = (
    MeasuredSolePoint("heel", (-15, -12, 4)),
    MeasuredSolePoint("toe", (22, -9, 3)),
    MeasuredSolePoint("back", (2, -15, 16)),
)


def test_repeat_geometry_is_check_only_no_averaging_or_flattening():
    repeated = (_POINTS[2], _POINTS[0], replace(_POINTS[1], xyz_face_mm=(22.1, -9, 3)))
    result = review_measured_club_sole(_POINTS, repeated, protocol=_PROTOCOL)
    np.testing.assert_array_equal(result.vertices_face_mm, tuple(row.xyz_face_mm for row in _POINTS))
    assert result.point_ids == ("heel", "toe", "back")
    assert result.repeat_max_mm == pytest.approx(.1)
    assert not result.physically_validated


@pytest.mark.parametrize(("change", "message"), (
    ({"contact_region_confirmed": False}, "Confirm"),
    ({"repeat_evidence_id": "primary survey"}, "separately identified"),
    ({"max_point_disagreement_mm": True}, "finite positive"),
    ({"measurement_frame_id": ""}, "coordinate frame"),
))
def test_requires_independent_physical_measurement_provenance(change, message):
    with pytest.raises(ValueError, match=message):
        review_measured_club_sole(_POINTS, _POINTS, protocol=replace(_PROTOCOL, **change))


def test_rejects_mismatched_names_conflicting_and_collinear_points():
    with pytest.raises(ValueError, match="same named"):
        review_measured_club_sole(
            _POINTS, (*_POINTS[:2], replace(_POINTS[2], point_id="other")), protocol=_PROTOCOL
        )
    with pytest.raises(ValueError, match="disagree"):
        review_measured_club_sole(
            _POINTS, (*_POINTS[:2], replace(_POINTS[2], xyz_face_mm=(2, -15, 18))), protocol=_PROTOCOL
        )
    bad = tuple(MeasuredSolePoint(str(i), (0, 0, i)) for i in range(3))
    with pytest.raises(ValueError, match="two in-plane directions"):
        review_measured_club_sole(bad, bad, protocol=_PROTOCOL)
