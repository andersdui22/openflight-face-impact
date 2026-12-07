"""Known explicit 2D landmark perturbations; nothing is physically validated."""

from hashlib import sha256

import pytest
from test_real_shot_live_metric import _native_sample, _scene

from openflight.camera.live_marker_holdout_review import review_native_marker_holdout
from openflight.camera.real_shot_live_metric import estimate_live_metric


def _native(*, curved, fast=False):
    data = _scene(curved, fast=fast)
    for index, frame, _ in data[1]:
        frame.driver_sample = _native_sample(index + 201)
    return data


def test_five_fully_observed_ids_can_each_be_checked_against_the_other_four():
    data = _native(curved=True, fast=True)
    result = review_native_marker_holdout(*data)
    assert len(result.cases) == 10
    assert result.endpoints_without_independent_holdout == ()
    assert [row.marker_id for row in result.cases[:5]] == list(data[0].marker_ids)
    assert result.original_luma_sha256 == tuple(sha256(frame.image).hexdigest() for _, frame, _ in data[1])
    assert result.delivery_sequences == (209, 210)
    assert all(row.held_out_residual_px < 1e-4 for row in result.cases)
    assert all(row.pose_origin_shift_mm < 1e-3 for row in result.cases)
    assert not result.sensor_contact_time_known
    assert not result.physically_validated


def test_four_observed_dots_do_not_imply_a_fifth_or_an_independent_quality_check():
    data = _native(curved=False)
    result = review_native_marker_holdout(*data)
    assert result.endpoints_without_independent_holdout == (8, 9)
    assert result.cases == ()
    data = _native(curved=True)
    partial = review_native_marker_holdout(*data)
    assert partial.endpoints_without_independent_holdout == (9,)
    assert {row.frame_index for row in partial.cases} == {8}


def test_marker_localization_error_detected_without_selecting_a_replacement_pose():
    data = _native(curved=True, fast=True)
    data[-1]["local_clubhead"]["frames"][0]["positions_px"][4][0] += .8
    metric = estimate_live_metric(*data, native_media_foundation=True)
    result = review_native_marker_holdout(*data)
    suspect, = [row for row in result.cases if row.frame_index == 8 and row.marker_id == data[0].marker_ids[4]]
    assert suspect.held_out_residual_px == pytest.approx(.8)
    assert suspect.pose_origin_shift_mm > 2
    assert any(row.held_out_residual_px > suspect.held_out_residual_px for row in result.cases if row is not suspect)
    assert result.baseline.x_mm == metric["impact"]["x_mm"]
    assert estimate_live_metric(*data, native_media_foundation=True) == metric


def test_native_gap_or_an_estimate_cannot_enter_as_an_original():
    data = _native(curved=True, fast=True)
    data[1][1][1].driver_sample = _native_sample(211)
    with pytest.raises(ValueError, match="consecutive Media Foundation"):
        review_native_marker_holdout(*data)
    data = _native(curved=True, fast=True)
    mark = data[-1]["local_clubhead"]["frames"][0]
    mark["marker_evidence"][0] = "estimated"
    mark["observed"][0] = False
    result = review_native_marker_holdout(*data)
    assert result.endpoints_without_independent_holdout == (8,)
    assert {row.frame_index for row in result.cases} == {9}


def test_disagreeing_held_out_marker_cannot_produce_a_supported_alternative_impact():
    data = _native(curved=True, fast=True)
    data[-1]["local_clubhead"]["frames"][0]["positions_px"][2][0] += 1.7
    baseline = estimate_live_metric(*data, native_media_foundation=True)
    result = review_native_marker_holdout(*data)
    disagree = [row for row in result.cases if row.held_out_residual_px is not None
                and row.held_out_residual_px > 1.5]
    assert disagree
    assert all(row.alternative_impact is None for row in disagree)
    assert all("Held-out dot disagrees" in row.withheld_reason for row in disagree)
    assert any(row.alternative_impact is not None for row in result.cases if row not in disagree)
    assert result.baseline.x_mm == baseline["impact"]["x_mm"]
    assert estimate_live_metric(*data, native_media_foundation=True) == baseline
