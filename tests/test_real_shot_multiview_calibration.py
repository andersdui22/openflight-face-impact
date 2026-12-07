"""Synthetic optical checks, not a physical ELP or club measurement."""

from dataclasses import replace

import numpy as np
import pytest

from openflight.camera.checkerboard_calibration import Checkerboard, CheckerboardCalibration
from openflight.camera.real_shot_multiview_calibration import (
    RegisteredMarkerView,
    calibrate_multiview_markers,
)

cv = pytest.importorskip("cv2")
SIZE = (640, 480)
CAMERA = CheckerboardCalibration(
    SIZE, np.array([[650.0, 0, 320.0], [0, 640.0, 240.0], [0, 0, 1.0]]),
    np.array([0.04, -0.07, 0.001, -0.002, 0.002]), 0.1, (0.12, 0.11, 0.13),
)
BOARD = Checkerboard(6, 5, 14.0)
POSES = (
    ((0.15, 0.1, 0.1), (-90, -70, 430)),
    ((-0.2, 0.22, 0.0), (-42, -58, 510)),
    ((0.32, -0.18, 0.05), (-64, -52, 396)),
    ((-0.04, -0.25, 0.0), (-51, -54, 566)),
    ((0.1, 0.35, 0.0), (-58, -42, 454)),
    ((-0.17, 0.11, 0.0), (-70, -44, 475)),
    ((0.19, -0.27, 0.0), (-80, -49, 452)),
)


def _case(count=5, depth=True, poses=POSES):
    points = np.array([[11, 10, 0], [55, 11, 0], [75, 38, 0], [27, 56, 0], [42, 41, 0.0]])
    if depth:
        points[:, 2] = [8, 20, 3, 10, 8]
    points = points[:count]
    views = []
    for index, (rotation, translation) in enumerate(poses):
        optics = (
            np.array(rotation, dtype=float), np.array(translation, dtype=float),
            CAMERA.camera_matrix, CAMERA.distortion,
        )
        corners, _ = cv.projectPoints(BOARD.object_points().astype(float), *optics)
        dots, _ = cv.projectPoints(points, *optics)
        views.append(RegisteredMarkerView(
            f"V{index}", SIZE, corners.reshape(-1, 2),
            {f"dot-{key}": tuple(dot) for key, dot in enumerate(dots.reshape(-1, 2))},
        ))
    return points, views[:4], views[4:]


def _solve(fit, validation, **overrides):
    limits = {"max_board_rms_px": 0.2, "max_marker_error_px": 0.35, "min_ray_angle_deg": 5.0}
    limits.update(overrides)
    return calibrate_multiview_markers(CAMERA, BOARD, fit, validation, **limits)


@pytest.mark.parametrize(("count", "depth"), [(4, False), (5, True)])
def test_recovers_arbitrary_metric_marker_geometry(count, depth):
    points, fit, test = _case(count, depth)
    result = _solve(fit, test)
    assert np.allclose(points, result.marker_xyz_board_mm, atol=1e-7)
    assert result.marker_ids == tuple(f"dot-{key}" for key in range(count))
    assert max(marker.held_out_max_error_px for marker in result.marker_quality) < 1e-7
    if depth:
        assert result.max_distance_from_fit_plane_mm > 1
    else:
        assert result.max_distance_from_fit_plane_mm < 1e-7
    assert not result.physically_validated


def _omit(view, label):
    return replace(view, marker_pixels_px={
        key: value for key, value in view.marker_pixels_px.items() if key != label
    })


def _corrupt(view, label, shift):
    markers = dict(view.marker_pixels_px)
    x, y = markers[label]
    markers[label] = x + shift, y
    return replace(view, marker_pixels_px=markers)


def test_partial_observations_per_view_are_respected():
    points, fit, test = _case()
    fit[0] = _omit(fit[0], "dot-4")
    test[1] = _omit(test[1], "dot-0")
    result = _solve(fit, test)
    assert np.allclose(points, result.marker_xyz_board_mm, atol=1e-7)
    assert result.marker_quality[-1].fit_view_ids == ("V1", "V2", "V3")
    assert result.marker_quality[0].held_out_view_ids == ("V4", "V6")
    assert len(result.board_view_rms_px) == 7


def test_rejects_marker_that_is_not_held_out_twice():
    _, fit, test = _case()
    test[0] = _omit(test[0], "dot-4")
    test[1] = _omit(test[1], "dot-4")
    with pytest.raises(ValueError, match="dot-4.*held-out observations"):
        _solve(fit, test)


def test_held_out_marker_position_does_not_change_fit():
    _, fit, test = _case()
    original = _solve(fit, test)
    test[0] = _corrupt(test[0], "dot-4", 0.3)
    shifted = _solve(fit, test)
    assert original.marker_xyz_board_mm == shifted.marker_xyz_board_mm
    assert shifted.marker_quality[-1].held_out_max_error_px == pytest.approx(0.3)
    test[0] = _corrupt(test[0], "dot-4", 0.2)
    with pytest.raises(ValueError, match="dot-4.*held-out marker projection"):
        _solve(fit, test)


def test_wrong_marker_association_fails_even_with_full_board():
    _, fit, test = _case()
    fit[0] = _corrupt(fit[0], "dot-4", 7.0)
    with pytest.raises(ValueError, match="dot-4.*fit marker projection"):
        _solve(fit, test)


def test_rejects_duplicate_geometry_across_splits():
    _, fit, test = _case()
    test[0] = replace(fit[0], view_id="not-the-same-id")
    with pytest.raises(ValueError, match="duplicate checkerboard"):
        _solve(fit, test)


def test_rejects_incorrect_board_corner():
    _, fit, test = _case()
    bad_corners = test[1].board_pixels_px.copy()
    bad_corners[0, 0] += 12
    test[1] = replace(test[1], board_pixels_px=bad_corners)
    with pytest.raises(ValueError, match="board RMS"):
        _solve(fit, test)


def test_rotation_only_does_not_provide_metric_depth():
    origin = np.array([44, 24, -410], dtype=float)
    poses = []
    for rotation, _ in POSES:
        rotation = np.array(rotation) * 0.6
        matrix, _ = cv.Rodrigues(np.array(rotation))
        poses.append((rotation, -(matrix @ origin)))
    _, fit, test = _case(poses=poses)
    with pytest.raises(ValueError, match="insufficient ray parallax"):
        _solve(fit, test)


def test_rejects_resolution_mismatch():
    _, fit, test = _case()
    test[0] = replace(test[0], image_size=(1280, 960))
    with pytest.raises(ValueError, match="dimensions"):
        _solve(fit, test)


def test_small_synthetic_pixel_error_has_reported_residual_and_reasonable_depth():
    points, fit, test = _case()
    rng = np.random.default_rng(2026)

    def simulate_noise(view):
        return replace(
            view,
            board_pixels_px=view.board_pixels_px + rng.normal(0, 0.02, view.board_pixels_px.shape),
            marker_pixels_px={
                label: tuple(value + rng.normal(0, 0.04, 2))
                for label, value in view.marker_pixels_px.items()
            },
        )

    result = _solve([simulate_noise(view) for view in fit], [simulate_noise(view) for view in test])
    assert np.linalg.norm(np.asarray(result.marker_xyz_board_mm) - points, axis=1).max() < 0.6
    assert 0.02 < max(marker.held_out_max_error_px for marker in result.marker_quality) < 0.35
    assert not result.physically_validated


def _recording_case(*, same_fit_and_holdout_luma=False):
    import json
    from hashlib import sha256

    points, fit, held_out = _case()
    mode = {"width": 640, "height": 480, "format": 2,
            "numerator": 210, "denominator": 1, "pixel_format": "NV12"}
    optical = {
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "recording_id": "separate-optics",
        "camera_identity": "viewer",
        "mode": mode,
        "board": {"columns": 6, "rows": 5, "square_size_mm": 14.0},
        "optics": {"camera_matrix": CAMERA.camera_matrix.tolist(), "distortion": CAMERA.distortion.tolist(),
                   "fit_rms_px": .1, "held_out_rms_px": [.11, .13, .15]},
    }
    frames, observations = [], []
    payloads = bytearray()
    for index, view in enumerate((*fit, *held_out)):
        # Give each original a distinct native payload, even when two views
        # share the exact same decoded luminance and differ only in chroma.
        y = 0 if same_fit_and_holdout_luma and index == len(fit) else index
        pixels = bytes([32 + y]) * (640 * 480) + bytes([128 + index]) * (640 * 480 // 2)
        digest = sha256(pixels).hexdigest()
        frames.append({"index": index, "sha256": digest, "size": len(pixels), "offset": len(payloads)})
        payloads.extend(pixels)
        observations.append({"index": index, "frame_sha256": digest,
                             "board_pixels_px": view.board_pixels_px.tolist(),
                             "marker_pixels_px": view.marker_pixels_px})
    manifest = {"id": "test-recording", "mode": mode, "identity": {"opened": "viewer"}, "frames": frames}
    data = {"rigid_board_attachment_confirmed": True, "optics_candidate_json": json.dumps(optical),
            "annotations": {"fit_views": observations[:4], "validation_views": observations[4:]}}
    return points, payloads, manifest, data


def test_recording_candidate_verifies_original_payloads_and_withholds_impact():
    from io import BytesIO

    from openflight.camera.real_shot_multiview_calibration import fit_recording_multiview_markers

    expected, payloads, manifest, data = _recording_case()
    result = fit_recording_multiview_markers(BytesIO(payloads), manifest, data)
    assert np.allclose(result["geometry"]["marker_xyz_board_mm"], expected)
    assert len(result["validation_images"]) == 3
    assert not result["metric_impact_ready"] and not result["physically_validated"]
    assert not result["face_surface_known"]
    with pytest.raises(ValueError, match="SHA-256"):
        fit_recording_multiview_markers(BytesIO(b"X" + payloads[1:]), manifest, data)


def test_refuses_unconfirmed_board_binding_or_duplicates():
    from io import BytesIO

    from openflight.camera.real_shot_multiview_calibration import fit_recording_multiview_markers

    _, payloads, manifest, data = _recording_case()
    with pytest.raises(ValueError, match="rigidly attached"):
        fit_recording_multiview_markers(BytesIO(payloads), manifest, {**data, "rigid_board_attachment_confirmed": False})
    data["annotations"]["validation_views"][0] = data["annotations"]["fit_views"][0]
    with pytest.raises(ValueError, match="different recorded frame payload"):
        fit_recording_multiview_markers(BytesIO(payloads), manifest, data)

def test_original_receipt_distinguishes_a_consistent_reversed_checkerboard():
    """Both fits converge, but equal frame bytes do not imply equal board axes."""
    from copy import deepcopy
    from io import BytesIO

    from openflight.camera.real_shot_multiview_calibration import fit_recording_multiview_markers

    _, payloads, manifest, data = _recording_case()
    original = fit_recording_multiview_markers(BytesIO(payloads), manifest, data)
    reversed_data = deepcopy(data)
    for split in reversed_data["annotations"].values():
        for row in split:
            row["board_pixels_px"].reverse()
    reversed_board = fit_recording_multiview_markers(BytesIO(payloads), manifest, reversed_data)
    for key in ("fit_images", "validation_images"):
        for forward, reverse in zip(original[key], reversed_board[key], strict=True):
            assert forward["index"] == reverse["index"]
            assert forward["sha256"] == reverse["sha256"]
            assert forward["ordered_board_pixels_sha256"] != reverse["ordered_board_pixels_sha256"]
    assert not np.allclose(
        original["geometry"]["marker_xyz_board_mm"], reversed_board["geometry"]["marker_xyz_board_mm"],
    )
    assert not original["physically_validated"] and not reversed_board["physically_validated"]


@pytest.mark.parametrize("count", (4, 5))
def test_fit_reprojection_refinement_recovers_exact_geometry(count):
    points, fit, held = _case(count, count == 5)
    result = _solve(fit, held, max_reprojection_shift_mm=.5)
    assert np.allclose(points, result.marker_xyz_board_mm, atol=1e-7)
    assert not result.physically_validated


def _mixed_depth_case():
    depths = (320., 410., 910., 1350., 440., 625., 750.)
    poses = tuple((rot, (*translation[:2], depth))
                  for (rot, translation), depth in zip(POSES, depths, strict=True))
    return _case(poses=poses)


def test_refinement_reduces_mixed_depth_position_error_in_fixed_noise_suite():
    expected, fit, held = _mixed_depth_case()
    rng = np.random.default_rng(20261206)
    before, after = [], []
    for _ in range(24):
        noisy = [
            replace(view, marker_pixels_px={
                key: tuple(pixel + rng.normal(0, .13, 2)) for key, pixel in view.marker_pixels_px.items()
            }) for view in fit
        ]
        baseline = _solve(noisy, held, max_marker_error_px=.8)
        updated = _solve(noisy, held, max_marker_error_px=.8, max_reprojection_shift_mm=4.)
        before.extend(np.linalg.norm(np.asarray(baseline.marker_xyz_board_mm) - expected, axis=1))
        after.extend(np.linalg.norm(np.asarray(updated.marker_xyz_board_mm) - expected, axis=1))
        assert not updated.physically_validated
    assert np.median(after) < .85 * np.median(before)


def test_refined_fit_never_uses_held_out_marker_pixels_and_still_rejects_bad_holdout():
    _, fit, held = _mixed_depth_case()
    fit[0] = _corrupt(fit[0], "dot-4", .18)
    original = _solve(fit, held, max_reprojection_shift_mm=2.)
    held[0] = _corrupt(held[0], "dot-4", .08)
    shifted = _solve(fit, held, max_reprojection_shift_mm=2.)
    assert shifted.marker_xyz_board_mm == original.marker_xyz_board_mm
    held.reverse()
    assert _solve(fit, held, max_reprojection_shift_mm=2.).marker_xyz_board_mm == original.marker_xyz_board_mm
    held[0] = _corrupt(held[0], "dot-4", 2.)
    with pytest.raises(ValueError, match="dot-4.*held-out marker projection"):
        _solve(fit, held, max_reprojection_shift_mm=2.)


def test_refinement_does_not_drop_outlier_or_override_small_shift_budget():
    _, fit, held = _mixed_depth_case()
    fit[0] = _corrupt(fit[0], "dot-4", .22)
    with pytest.raises(ValueError, match="dot-4.*refinement shift"):
        _solve(fit, held, max_reprojection_shift_mm=.0001)
    fit[0] = _corrupt(fit[0], "dot-4", 7.)
    with pytest.raises(ValueError, match="dot-4.*fit marker projection"):
        _solve(fit, held, max_reprojection_shift_mm=2.)


def test_refinement_does_not_impute_missing_marker_observations():
    _, fit, held = _mixed_depth_case()
    fit[0] = _omit(fit[0], "dot-4")
    fit[1] = _omit(fit[1], "dot-4")
    with pytest.raises(ValueError, match="dot-4.*needs three fit"):
        _solve(fit, held, max_reprojection_shift_mm=2.)


@pytest.mark.parametrize("limit", [0., -1., float("inf"), True, "2"])
def test_refinement_requires_explicit_positive_finite_bound(limit):
    _, fit, held = _case()
    with pytest.raises(ValueError, match="reprojection shift"):
        _solve(fit, held, max_reprojection_shift_mm=limit)


def test_board_depth_sensitivity_distinguishes_shallow_and_diverse_fit_views():
    narrow = (
        ((0., 0., 0.), (-80, -55, 460)),
        ((0., 0., 0.), (-60, -55, 460)),
        ((0., 0., 0.), (-40, -55, 460)),
        ((0., 0., 0.), (-20, -55, 460)),
        *POSES[4:],
    )
    _, narrow_fit, narrow_test = _case(poses=narrow)
    _, wide_fit, wide_test = _case()
    shallow = _solve(narrow_fit, narrow_test)
    diverse = _solve(wide_fit, wide_test)
    assert shallow.marker_quality[0].fit_max_error_px < 1e-7
    assert diverse.marker_quality[0].fit_max_error_px < 1e-7
    assert (
        shallow.marker_quality[0].board_depth_response_mm_per_px
        > diverse.marker_quality[0].board_depth_response_mm_per_px > 0
    )


def test_board_depth_sensitivity_is_derived_from_fit_views_only():
    _, fit, heldout = _case()
    original = _solve(fit, heldout)
    heldout[0] = _corrupt(heldout[0], "dot-4", .3)
    shifted = _solve(fit, heldout)
    assert shifted.marker_quality[-1].held_out_max_error_px == pytest.approx(.3)
    assert (
        shifted.marker_quality[-1].board_depth_response_mm_per_px
        == original.marker_quality[-1].board_depth_response_mm_per_px
    )


def test_board_depth_sensitivity_matches_independent_finite_difference_projection():
    xyz, fit, heldout = _case()
    point = xyz[0]
    step = 1e-3

    def project(p):
        return np.concatenate([
            cv.projectPoints(
                p.reshape(1, 3), np.array(rotation), np.array(translation, dtype=float),
                CAMERA.camera_matrix, CAMERA.distortion,
            )[0].ravel()
            for rotation, translation in POSES[:4]
        ])

    directions = np.eye(3) * step
    jac = np.column_stack([
        (project(point + offset) - project(point - offset)) / (2 * step)
        for offset in directions
    ])
    expected = np.linalg.norm(np.linalg.pinv(jac)[2])
    assert _solve(fit, heldout).marker_quality[0].board_depth_response_mm_per_px == pytest.approx(
        expected, rel=1e-6,
    )



def test_rejects_repeated_decoded_luminance_across_fit_and_held_out():
    from io import BytesIO

    from openflight.camera.real_shot_multiview_calibration import fit_recording_multiview_markers

    _, payloads, manifest, data = _recording_case(same_fit_and_holdout_luma=True)
    fit = data["annotations"]["fit_views"][0]
    held_out = data["annotations"]["validation_views"][0]
    assert fit["frame_sha256"] != held_out["frame_sha256"]
    assert fit["board_pixels_px"] != held_out["board_pixels_px"]
    with pytest.raises(ValueError, match="distinct luminance"):
        fit_recording_multiview_markers(BytesIO(payloads), manifest, data)


def test_reversed_corner_order_does_not_make_an_existing_fit_view_independent():
    points, fit, heldout = _case()
    rotation, translation = map(lambda row: np.array(row, dtype=float), POSES[0])
    board_rotation = cv.Rodrigues(rotation)[0]
    # Reverse both board axes while preserving the original corner pixels.
    # This is coherent geometry but not separate evidence from another view.
    width = (BOARD.columns - 1) * BOARD.square_size_mm
    height = (BOARD.rows - 1) * BOARD.square_size_mm
    reversed_xyz = np.column_stack((width - points[:, 0], height - points[:, 1], points[:, 2]))
    camera_xyz = reversed_xyz @ board_rotation.T + translation
    pixels, _ = cv.projectPoints(
        camera_xyz, np.zeros(3), np.zeros(3), CAMERA.camera_matrix, CAMERA.distortion,
    )
    reused = RegisteredMarkerView(
        "reordered-view", SIZE, fit[0].board_pixels_px[::-1],
        {label: tuple(point) for label, point in zip(fit[0].marker_pixels_px, pixels[:, 0], strict=True)},
    )
    with pytest.raises(ValueError, match="duplicate checkerboard"):
        _solve(fit, [reused, *heldout[1:]])


def test_recording_board_scale_can_differ_from_saved_optics():
    from io import BytesIO

    from openflight.camera.real_shot_multiview_calibration import fit_recording_multiview_markers

    _, payloads, manifest, data = _recording_case()
    original = fit_recording_multiview_markers(BytesIO(payloads), manifest, data)
    overridden = fit_recording_multiview_markers(
        BytesIO(payloads), manifest, {**data, "club_board_square_size_mm": 20.0}
    )
    assert overridden["club_board"]["square_size_mm"] == 20.0
    assert overridden["optics_candidate_file_sha256"] == original["optics_candidate_file_sha256"]
    original_mm = np.asarray(original["geometry"]["marker_xyz_board_mm"])
    override_mm = np.asarray(overridden["geometry"]["marker_xyz_board_mm"])
    assert np.allclose(override_mm, original_mm * (20.0 / BOARD.square_size_mm))
    assert not overridden["metric_impact_ready"]


def test_reports_multiple_held_out_marker_failures_and_exact_views():
    _, fit, check = _case()
    check[0] = _corrupt(check[0], "dot-1", 1.0)
    check[1] = _corrupt(check[1], "dot-4", 1.0)
    with pytest.raises(ValueError) as failure:
        _solve(fit, check)
    message = str(failure.value)
    for dot, view in (("dot-1", check[0]), ("dot-4", check[1])):
        assert f"{dot}: held-out marker projection exceeds" in message
        assert f"frame {view.view_id}: 1.000 px" in message


@pytest.mark.parametrize("value", [True, "20", 0, 251, None, float("nan")])
def test_invalid_club_board_scale_does_not_fall_back(value):
    from io import BytesIO

    from openflight.camera.real_shot_multiview_calibration import fit_recording_multiview_markers

    _, payloads, manifest, data = _recording_case()
    with pytest.raises(ValueError, match="measured checkerboard square size"):
        fit_recording_multiview_markers(
            BytesIO(payloads), manifest, {**data, "club_board_square_size_mm": value}
        )
