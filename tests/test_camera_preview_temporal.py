"""Multi-frame preview diagnostics preserve raw pixels and abstain on weak evidence."""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.camera_preview_temporal import assess_preview_sequence
from openflight.camera.camera_preview_views import PreviewView

# pylint: disable=no-member


def _scene(seed, blur_sigma=0, marker=216, ball_radius=22, ball_x=56, second_ball=False):
    image = np.full((160, 240), 35, dtype=np.uint8)
    cv.circle(image, (ball_x, 76), ball_radius, 185, -1)
    if second_ball:
        cv.circle(image, (106, 104), ball_radius, 185, -1)
    if blur_sigma:
        image = cv.GaussianBlur(image, (0, 0), blur_sigma)
    cv.rectangle(image, (129, 42), (211, 121), 153, -1)
    for dot in ((153, 63), (187, 61), (158, 101), (182, 109)):
        cv.circle(image, dot, 2, marker, -1)
    rng = np.random.default_rng(seed)
    jitter = rng.integers(-1, 2, image.shape, dtype=np.int16)
    image = (image + jitter).clip(0, 255).astype(np.uint8)
    image.setflags(write=False)
    return image


def test_independent_observations_and_comparable_noise():
    raws = [_scene(index) for index in range(5)]
    before = [image.tobytes() for image in raws]
    result = assess_preview_sequence(raws, PreviewView(ball_edge=40))
    assert result["source"] == "recent_raw_preview_frames"
    sample = result["sequence"]
    assert sample["status"] == "diagnostic"
    assert sample["unique_round_contour_frames"] == sample["face_outline_candidate_frames"] == 5
    assert sample["marker_candidate_counts"] == [4] * 5
    assert sample["marker_local_contrast_median"] > 50
    assert sample["temporal_noise_proxy"] == {"median_pair_p90_abs_delta_luma": 2, "eligible_pairs": 4}
    assert sample["edge_spread_proxy"]["eligible_frames"] == 5
    assert sample["edge_spread_proxy"]["median_transition_px"] < 2
    assert [image.tobytes() for image in raws] == before


def test_reports_relative_blur_proxy_and_refuses_scene_changes():
    sharp = [_scene(index) for index in (1, 2, 3)]
    softer = [_scene(index, blur_sigma=1.6) for index in (1, 2, 3)]
    options = PreviewView(ball_edge=35)
    first, second = [assess_preview_sequence(images, options)["sequence"] for images in (sharp, softer)]
    assert second["edge_spread_proxy"]["median_transition_px"] > first["edge_spread_proxy"]["median_transition_px"]
    switching = [np.full((100, 160), value, dtype=np.uint8) for value in (48, 96, 182, 100)]
    assert assess_preview_sequence(switching, options)["sequence"]["temporal_noise_proxy"] is None


def test_duplicates_are_explicit_and_never_justify_threshold_suggestion():
    dark = _scene(1, marker=185)
    result = assess_preview_sequence([dark, _scene(2, marker=185), dark, dark], PreviewView())
    sample = result["sequence"]
    assert sample["status"] == "insufficient_distinct_frames"
    assert sample["unique_frames"] == sample["repeated_sampled_frames"] == 2
    assert sample["marker_local_contrast_median"] is None
    assert sample["temporal_noise_proxy"] is sample["edge_spread_proxy"] is None
    assert result["preview_suggestions"] == {}
    assert any("Insufficient independent images" in tip for tip in result["sequence_suggestions"])


def test_same_preview_hint_requires_three_independent_supporting_frames():
    weak = [_scene(seed, marker=185) for seed in range(3)]
    mixed = [*weak[:2], _scene(4), _scene(5)]
    assert assess_preview_sequence(weak, PreviewView())["preview_suggestions"] == {"marker_level": 180}
    assert assess_preview_sequence(mixed, PreviewView())["preview_suggestions"] == {}


def test_mode_and_window_bounds():
    frame = _scene(1)
    with pytest.raises(ValueError, match="between one"):
        assess_preview_sequence([frame] * 13, PreviewView())
    with pytest.raises(ValueError, match="same-mode"):
        assess_preview_sequence([frame, frame[:100]], PreviewView())


def test_ball_preview_hint_requires_stable_closed_candidate(monkeypatch):
    from openflight.camera import camera_preview_temporal as temporal

    frames = [np.full((64, 80), value, dtype=np.uint8) for value in (1, 2, 3, 4)]
    options = PreviewView(ball_edge=100)
    measures = [{"round_count": 0, "unique_round_contour": False}] * 4
    monkeypatch.setattr(temporal, "_edges", lambda image, level: image)
    monkeypatch.setattr(temporal, "_round_contours", lambda image: [((35, 29), (24, 26), 0)])
    assert temporal._ball_preview_hint(frames, options, measures) == {"ball_edge": 80}
    monkeypatch.setattr(temporal, "_round_contours",
                        lambda image: [((35 + 8 * image[0, 0], 29), (24, 26), 0)])
    assert not temporal._ball_preview_hint(frames, options, measures)


def test_distinguishes_repeated_uniform_luma_from_repeated_structured_luma():
    options = PreviewView()
    structured = _scene(1)
    uniform = np.ones_like(structured)
    assert assess_preview_sequence([uniform] * 5, options)["sequence"]["repeated_luma_kind"] == "uniform"
    assert assess_preview_sequence([structured] * 5, options)["sequence"]["repeated_luma_kind"] == "structured"
    for images in ([uniform], [uniform, structured, uniform]):
        report = assess_preview_sequence(images, options)
        assert report["sequence"]["repeated_luma_kind"] is None



@pytest.mark.parametrize("radius, expected", [(7, "below"), (22, "at_or_above")])
def test_reports_consistent_circle_size_without_claiming_ball_identity(radius, expected):
    scene = [_scene(seed, ball_radius=radius) for seed in range(5)]
    report = assess_preview_sequence(scene, PreviewView(ball_edge=40))["sequence"]
    result = report["stationary_round_candidate_size"]
    assert result["observations"] == 5
    assert result["median_radius_px"] == pytest.approx(radius, abs=1)
    assert result["relative_to_minimum"] == expected
    assert result["live_rim_minimum_radius_px"] == 10


def test_round_size_withheld_for_repeats_moving_contour_and_ambiguous_round_objects():
    still = _scene(1, ball_radius=7)
    moving = [_scene(seed, ball_radius=7, ball_x=25 + seed * 12) for seed in range(5)]
    mixed = [_scene(seed, ball_radius=7, second_ball=seed == 2) for seed in range(5)]
    for frames in ([still] * 5, moving, mixed):
        report = assess_preview_sequence(frames, PreviewView(ball_edge=40))["sequence"]
        assert report["stationary_round_candidate_size"] is None


def test_reuses_raw_rim_gate_separately_from_stationary_round_candidate_size():
    options = PreviewView(ball_edge=36)
    good = [_scene(seed) for seed in range(5)]
    # Still has a closed round shape with sufficient radius, but not the raw margin
    # needed to distinguish the contour from the outer reference annulus.
    edge = [_scene(seed, ball_x=32) for seed in range(5)]
    for images, accepted in ((good, 5), (edge, 0)):
        result = assess_preview_sequence(images, options)["sequence"]
        assert result["stationary_round_candidate_size"]["relative_to_minimum"] == "at_or_above"
        report = result["optical_rim_precheck"]
        assert report["status"] == "tested" and report["tested"] == 5
        assert report["supported"] == accepted
        assert sum(reason["frames"] for reason in report["failure_reasons"]) == 5 - accepted


def test_precheck_withholds_when_small_ambiguous_moving_or_repeated():
    options = PreviewView(ball_edge=36)
    small = [_scene(seed, ball_radius=7) for seed in range(5)]
    ambiguous = [_scene(seed, second_ball=True) for seed in range(5)]
    moving = [_scene(seed, ball_x=42 + 12 * seed) for seed in range(5)]
    for images, status in (
        (small, "size_not_consistently_supported"),
        (ambiguous, "no_stable_unique_candidate"),
        (moving, "no_stable_unique_candidate"),
    ):
        result = assess_preview_sequence(images, options)["sequence"]["optical_rim_precheck"]
        assert result == {"status": status, "tested": 0}
    assert assess_preview_sequence([small[0]] * 5, options)["sequence"]["optical_rim_precheck"] is None


def test_reports_near_ceiling_dots_even_without_whole_frame_saturation():
    frames = [_scene(i, marker=255 if i in (0, 2) else 215) for i in range(4)]
    raw = [image.tobytes() for image in frames]
    result = assess_preview_sequence(frames, PreviewView(ball_edge=36))
    sequence = result["sequence"]
    assert sequence["near_ceiling_frame_count"] == 0
    assert sequence["marker_candidate_luma_ceiling"] == 250
    assert sequence["marker_candidate_counts"] == [4] * 4
    assert sequence["near_ceiling_marker_candidate_counts"] == [4, 0, 4, 0]
    assert sequence["optical_rim_precheck"]["supported"] == 4
    assert [image.tobytes() for image in frames] == raw


def test_marker_ceiling_review_distinguishes_unavailable_candidate_extraction(monkeypatch):
    from openflight.camera import camera_preview_temporal as temporal

    def crowded(_image, _level):
        raise ValueError("Too many candidate components")

    monkeypatch.setattr(temporal, "_marker_components", crowded)
    report = assess_preview_sequence([_scene(i) for i in range(3)], PreviewView())["sequence"]
    assert report["marker_candidate_counts"] == [None] * 3
    assert report["near_ceiling_marker_candidate_counts"] == [None] * 3


def test_dark_scene_with_repeated_local_ceiling_warns_against_brighter_reflections():
    def dark(seed, marker):
        raw = _scene(seed, marker=marker)
        return np.where(raw < 50, 8, raw).astype(np.uint8)

    bright = [dark(seed, marker=253) for seed in range(5)]
    result = assess_preview_sequence(bright, PreviewView(ball_edge=40))
    assert result["sequence"]["dark_frame_count"] == 5
    assert result["sequence"]["near_ceiling_frame_count"] == 0
    assert result["sequence"]["near_ceiling_marker_candidate_counts"] == [4] * 5
    assert any("Keep the short-exposure profile" in tip for tip in result["sequence_suggestions"])
    assert not any("First compare added continuous light" in tip for tip in result["sequence_suggestions"])

    far_from_ceiling = [dark(seed, marker=216) for seed in range(5)]
    ordinary = assess_preview_sequence(far_from_ceiling, PreviewView(ball_edge=40))
    assert any("First compare added continuous light" in tip for tip in ordinary["sequence_suggestions"])

    mixed = [*bright[:2], *far_from_ceiling[2:]]
    limited = assess_preview_sequence(mixed, PreviewView(ball_edge=40))
    assert not any("Keep the short-exposure profile" in tip for tip in limited["sequence_suggestions"])


def test_local_round_edge_saturation_cannot_look_like_a_sharp_ball_preview():
    images = []
    for index in range(3):
        image = _scene(index).copy()
        ball_side = image[:, :105]
        ball_side[ball_side > 170] = 255
        images.append(image)
    report = assess_preview_sequence(images, PreviewView(ball_edge=40))
    sample = report["sequence"]
    assert sample["unique_round_contour_frames"] == 3
    assert sample["near_ceiling_frame_count"] == 0
    assert sample["edge_spread_proxy"] is None
    assert sample["local_round_edge_ceiling_frames"] == 3
    assert any("round candidate is locally near the luma ceiling" in line
               for line in report["sequence_suggestions"])


def test_unrelated_bright_dots_do_not_veto_unclipped_round_edge_spread():
    frames = [_scene(index, marker=255) for index in range(3)]
    result = assess_preview_sequence(frames, PreviewView(ball_edge=40))["sequence"]
    assert result["local_round_edge_ceiling_frames"] == 0
    assert result["edge_spread_proxy"]["eligible_frames"] == 3


def test_marker_threshold_hint_requires_repeatable_pixels_not_just_equal_dot_counts():
    frames = [_scene(seed, marker=185).copy() for seed in range(3)]
    for image, coordinates in zip(frames, ((149, 73), (161, 83), (175, 83)), strict=True):
        cv.circle(image, (153, 63), 2, 153, -1)
        cv.circle(image, coordinates, 2, 185, -1)
    result = assess_preview_sequence(frames, PreviewView())
    assert result["sequence"]["unique_frames"] == 3
    assert result["preview_suggestions"] == {}

    stable = [_scene(seed, marker=185) for seed in range(3)]
    hint = assess_preview_sequence([*stable, frames[0]], PreviewView())
    assert hint["preview_suggestions"] == {"marker_level": 180}
