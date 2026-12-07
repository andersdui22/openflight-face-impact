import numpy as np
import pytest

from openflight.camera.real_shot_profile_recognition import recognize_profile

FOUR = [[20, 20], [66, 23], [30, 50], [62, 57]]
FIVE = FOUR + [[46, 16]]
UNRELATED = [[12, 14], [66, 14], [12, 27], [66, 27]]


@pytest.mark.parametrize("layout", [FOUR, FIVE])
def test_recognizes_exact_layout_despite_reordering_and_similarity_pose(layout):
    xy = np.asarray(layout) @ np.array([1, 1j])
    moved = xy * 1.3 * np.exp(0.35j) + (45 + 17j)
    observed = np.column_stack((moved.real, moved.imag))[::-1]
    result = recognize_profile(observed, [{"reference_px": UNRELATED}, {"reference_px": layout}])
    assert result["profile_index"] == 1
    assert result["rms_px"] < 1e-8


def test_abstains_when_saved_profiles_share_similar_geometry():
    almost_same = np.asarray(FOUR) + [[0, 0], [1, 0], [0, 0], [0, 1]]
    assert recognize_profile(FOUR, [{"reference_px": FOUR}, {"reference_px": almost_same}]) is None


def test_abstains_if_a_fifth_dot_could_be_missing():
    assert recognize_profile(FOUR, [{"reference_px": FIVE}]) is None
    assert recognize_profile(FOUR, [{"reference_px": FOUR}, {"reference_px": FIVE}]) is None


def test_abstains_on_unrelated_or_degenerate_inputs():
    assert recognize_profile(UNRELATED, [{"reference_px": FOUR}]) is None
    assert recognize_profile([[10, 10]] * 4, [{"reference_px": FOUR}]) is None
    assert recognize_profile(FOUR, [{"reference_px": [[10, 10], [50]]}]) is None


@pytest.mark.parametrize("profiles", ([FOUR, FIVE], [FIVE, FOUR]))
def test_abstains_if_a_fifth_visible_dot_could_be_an_unrelated_reflection(profiles):
    assert recognize_profile(FIVE, [{"reference_px": points} for points in profiles]) is None


def test_a_four_dot_subset_alone_cannot_win_a_five_candidate_comparison():
    assert recognize_profile(FIVE, [{"reference_px": FOUR}]) is None
