"""Fresh measured club motion can corroborate an otherwise ambiguous departure."""

from types import SimpleNamespace

import numpy as np
import pytest

from openflight.camera.live_ball_occlusion import unsupported_ball_occlusion
from openflight.camera.real_shot_marker_profile import GEOMETRIC_REACQUISITION


@pytest.mark.parametrize(("evidence", "policy", "duplicate", "withheld"), (
    (["observed"] * 3, "club_profile", False, False),
    (["observed", "weak_observed", "estimated"], "club_profile", False, True),
    (["observed"] * 3, GEOMETRIC_REACQUISITION, False, True),
    ([], "club_profile", False, True),
    ([], "club_profile", True, False),
))
def test_foreground_needs_independent_measured_approach(evidence, policy, duplicate, withheld):
    reference = np.zeros((120, 160), dtype=np.uint8)
    outgoing = reference.copy()
    outgoing[30:90, 38:81] = 60
    frames = [
        (10, SimpleNamespace(image=reference), False),
        (11, SimpleNamespace(image=outgoing), False),
        (12, SimpleNamespace(image=outgoing.copy()), duplicate),
    ]
    report = {"frames": [
        {"index": index, "ball": {"x": x, "y": 60, "radius": 10}, "duplicate": repeated}
        for (index, _, repeated), x in zip(frames, (70, 81, 92), strict=True)
    ]}
    approach = [
        {"index": index, "positions_px": [(x, 56), (x + 5, 65), (x - 3, 73)],
         "marker_evidence": evidence, "candidate_policy": policy}
        for index, x in ((9, 20), (10, 52))
    ]
    shot = {"ball_lock_px": (70, 60), "ball_lock_radius_px": 10, "departure_confirmed_index": 12,
            "local_clubhead": {"frames": approach}}
    assert unsupported_ball_occlusion(frames, report, shot, (10, 11)) is withheld


@pytest.mark.parametrize(("ball_separates", "following_gap", "withheld"), (
    (True, False, False), (False, False, True), (True, True, True),
))
def test_observed_transit_and_ball_separation_disambiguate_large_foreground(
    ball_separates, following_gap, withheld,
):
    reference = np.zeros((120, 160), dtype=np.uint8)
    outgoing = reference.copy()
    outgoing[20:100, 40:95] = 60
    frames = [
        (index, SimpleNamespace(image=image, driver_sample={
            "delivery_sequence": index + (3 if following_gap and index == 12 else 0),
        }), False)
        for index, image in ((10, reference), (11, outgoing), (12, outgoing))
    ]
    report = {"frames": [
        {"index": index, "ball": {"x": x, "y": 60, "radius": 10}, "duplicate": False}
        for index, x in ((10, 70), (11, 94), (12, 132 if ball_separates else 112))
    ]}
    rows = []
    for index, x, flags in ((10, 58, (True, False, True)), (11, 87, (True, True, True)),
                            (12, 104, (True, True, True))):
        rows.append({"index": index, "positions_px": [(x, 56), (x + 5, 65), (x - 3, 73)],
                     "observed": flags})
    shot = {"ball_lock_px": (70, 60), "ball_lock_radius_px": 10, "departure_confirmed_index": 12,
            "local_clubhead": {"frames": rows}}
    assert unsupported_ball_occlusion(frames, report, shot, (10, 11)) is withheld


@pytest.mark.parametrize(("sequences", "discontinuity", "withheld"), (
    ((98, 99, 100, 101), None, False),
    ((98, 104, 105, 106), None, True),
    ((98, 99, 104, 105), None, True),
    ((98, 99, 100, 101), 10, True),
    ((98, 99, None, 101), None, True),
    ((None, None, None, None), None, False),
))
def test_passing_markers_cannot_excuse_ball_occlusion_across_a_native_delivery_gap(
    sequences, discontinuity, withheld,
):
    reference = np.zeros((120, 160), dtype=np.uint8)
    outgoing = reference.copy()
    outgoing[30:90, 38:81] = 60
    frames = [
        (index, SimpleNamespace(
            image=reference.copy() if index < 11 else outgoing.copy(),
            driver_sample=(
                {"delivery_sequence": sequence, "discontinuity": discontinuity == index}
                if sequence is not None else None
            ),
        ), False)
        for index, sequence in zip(range(9, 13), sequences, strict=True)
    ]
    report = {"frames": [
        {"index": index, "ball": {"x": x, "y": 60, "radius": 10}, "duplicate": False}
        for index, x in ((10, 70), (11, 81), (12, 92))
    ]}
    approach = [
        {"index": index, "positions_px": [(x, 56), (x + 5, 65), (x - 3, 73)],
         "marker_evidence": ["observed"] * 3, "candidate_policy": "club_profile"}
        for index, x in ((9, 20), (10, 52))
    ]
    shot = {"ball_lock_px": (70, 60), "ball_lock_radius_px": 10, "departure_confirmed_index": 12,
            "local_clubhead": {"frames": approach}}
    assert unsupported_ball_occlusion(frames, report, shot, (10, 11)) is withheld
