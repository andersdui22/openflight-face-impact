"""Model-dependent sensitivity evidence; not a physical experiment."""

from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest
import test_real_shot_metric as metric_fixture
import test_real_shot_pose_3d as pose_fixture

from openflight.camera.real_shot_contact_geometry import bound_image_contact_hypotheses
from openflight.camera.real_shot_metric import ContactHypothesis
from openflight.camera.rigid_frame import RigidFrameTransform

RADIUS = metric_fixture.RADIUS
XY = np.array([12.0, -9.0])


def _solve(curved, hypotheses):
    return metric_fixture._solve(metric_fixture._face(curved), hypotheses[0], hypotheses[1:])


def _translated_center(item, delta_local):
    return replace(item, ball_center_camera_mm=(
        item.ball_center_camera_mm + item.camera_from_face.rotation @ delta_local
    ))


def _translated_pose(item, delta_local):
    original = item.camera_from_face
    translated = original.translation_mm + original.rotation @ delta_local
    return replace(item, camera_from_face=RigidFrameTransform(original.rotation, translated))


def _width(result):
    return result.x_bounds_mm[1] - result.x_bounds_mm[0]


@pytest.mark.parametrize("curved", (False, True))
def test_controlled_ball_and_pose_translation(curved):
    nominal = metric_fixture._hypothesis(*XY, curved)
    result = _solve(curved, [
        nominal, _translated_center(nominal, [0.8, 0, 0]), _translated_center(nominal, [-0.8, 0, 0]),
    ])
    assert result is not None
    np.testing.assert_allclose([result.x_mm, result.y_mm], XY, atol=1e-8)
    width = _width(result)
    print(f"{curved=} ±0.8mm lateral ball center: X envelope width {width:.6f} mm")
    assert width == pytest.approx(1.6 if not curved else 1.4826, abs=0.005)
    changed_pose = _solve(curved, [
        nominal, _translated_pose(nominal, [-0.8, 0, 0]), _translated_pose(nominal, [0.8, 0, 0]),
    ])
    assert changed_pose is not None
    assert _width(changed_pose) == pytest.approx(width)
    # Downstream uncertainty only proves what the supplied hypotheses explore.
    for shift in (0.25, 0.6):
        result = _solve(curved, [
            nominal, _translated_center(nominal, [0, 0, shift]),
            _translated_center(nominal, [0, 0, -shift]),
        ])
        print(f"{curved=} ±{shift}mm normal ball center: {'estimate' if result else 'abstain'}")
        # Boundary tests are not used as a physical tolerance recommendation.
        if shift == 0.6:
            assert result is None


def _scene(curved, *, focal_scale=1.0, marker_z_bias_mm=0.0, rotate_delta=0.0, ball_step_mm=0.0):
    cal = pose_fixture.CAL
    mode = {"width": 640, "height": 480, "pixel_format": "NV12"}
    intrinsic = cal.camera_matrix.copy()
    intrinsic[0, 0] *= focal_scale
    intrinsic[1, 1] *= focal_scale
    coordinates = pose_fixture.LANDMARKS.astype(float)
    if curved:
        x, y = coordinates.T
        z = np.sqrt(270**2 - x**2) - 270 + np.sqrt(240**2 - y**2) - 240
    else:
        z = np.zeros(len(coordinates))
    xyz = np.column_stack((coordinates, z))
    names = [f"dot-{index}" for index in range(len(xyz))]
    center_fixture = metric_fixture._hypothesis(*XY, curved)
    centre_local = center_fixture.camera_from_face.inverse().apply(
        center_fixture.ball_center_camera_mm[None, :]
    )[0]
    rotation, translation = pose_fixture.ROTATION, pose_fixture.TRANSLATION
    centre = rotation @ centre_local + translation
    endpoints = []
    for amount, index in [(-0.5, 28), (0.5, 29)]:
        endpoint_rotation = rotation @ pose_fixture.cv.Rodrigues(
            np.array([0.0, rotate_delta * amount, 0.0])
        )[0]
        endpoint_translation = translation + rotation @ (amount * np.array([16., 0, 4.]))
        image_markers = pose_fixture._project(xyz, endpoint_rotation, endpoint_translation)
        endpoint_centre = centre + rotation @ (amount * np.array([ball_step_mm, 0., 0.]))
        rim = pose_fixture._rim(endpoint_centre, RADIUS, np.linspace(0, 2 * np.pi, 16, endpoint=False))
        endpoints.append({
            "index": index,
            "markers": [
                {"id": marker, "status": "observed", "xy_px": pixel.tolist()}
                for marker, pixel in zip(names, image_markers)
            ],
            "silhouette_rim_px": rim.tolist(), "ball_pixel_evidence": "observed_silhouette_rim",
        })
    xyz[:, 2] += marker_z_bias_mm
    manifest = {"identity": {"opened": "synthetic camera"}, "mode": mode}
    document = {
        "departure_bracket_indexes": [28, 29], "ball_radius_mm": RADIUS,
        "bound_image_evidence": {
            "marker_binding_source": "known synthetic marker IDs",
            "phase_model_evidence": "known synthetic brackets; variations are a sensitivity experiment",
            "optics_candidate": {
                "schema": "openflight-real-shot-calibration-candidate-v1",
                "camera_identity": "synthetic camera", "mode": mode,
                "optics": {
                    "camera_matrix": intrinsic.tolist(), "distortion": cal.distortion.tolist(),
                    "fit_rms_px": cal.fit_rms_px, "held_out_rms_px": list(cal.validation_rms_px),
                },
            },
            "measured_marker_xyz_mm": dict(zip(names, xyz.tolist())),
            "endpoints": endpoints, "phase_hypotheses": [0.5, 0.47, 0.53],
        },
    }
    return manifest, document


@pytest.mark.parametrize("curved", (False, True))
def test_bound_endpoint_pose_ball_and_phase_sensitivity(curved):
    manifest, document = _scene(curved, rotate_delta=np.deg2rad(4))
    hypotheses = bound_image_contact_hypotheses(manifest, document)
    result = _solve(curved, hypotheses)
    assert result is not None
    np.testing.assert_allclose([result.x_mm, result.y_mm], XY, atol=1e-5)
    assert not result.physically_validated
    print(f"{curved=} phase ±0.03 with 16mm/frame X, 4mm/frame Z and 4deg/frame: X envelope {_width(result):.6f} mm")
    wider = deepcopy(document)
    wider["bound_image_evidence"]["phase_hypotheses"] = [0.5, 0.35, 0.65]
    assert _solve(curved, bound_image_contact_hypotheses(manifest, wider)) is None
    print(f"{curved=} phase ±0.15: abstain")


@pytest.mark.parametrize("curved", (False, True))
@pytest.mark.parametrize(("focal_scale", "marker_z_bias", "expect_abstain"), (
    (1.002, 0.0, False),
    (1.030, 0.0, True),
    (1.000, 0.1, False),
    (1.000, 0.5, True),
))
def test_input_calibration_and_face_frame_sensitivity(curved, focal_scale, marker_z_bias, expect_abstain):
    manifest, document = _scene(curved, focal_scale=focal_scale, marker_z_bias_mm=marker_z_bias)
    hypotheses = bound_image_contact_hypotheses(manifest, document)
    metric = _solve(curved, hypotheses)
    offset = None if metric is None else float(np.linalg.norm(XY - [metric.x_mm, metric.y_mm]))
    print(f"{curved=} {focal_scale=:.3f} {marker_z_bias=:.2f} {offset=}")
    assert (metric is None) is expect_abstain
    if metric is not None:
        assert not metric.physically_validated
        assert offset < 0.1


def test_recorded_estimate_does_not_replace_pose_evidence():
    manifest, document = _scene(False)
    document["bound_image_evidence"]["endpoints"][0]["markers"][0]["status"] = "estimated"
    with pytest.raises(ValueError, match="weak or estimated"):
        bound_image_contact_hypotheses(manifest, document)


def test_same_point_and_ball_motion_do_not_define_an_interval_by_themselves():
    nominal = metric_fixture._hypothesis(*XY)
    assert _solve(False, [nominal, nominal, ContactHypothesis(
        nominal.camera_from_face, nominal.ball_center_camera_mm,
    )]) is None


@pytest.mark.parametrize("curved", (False, True))
def test_pose_orientation_uncertainty_can_force_abstention(curved):
    nominal = metric_fixture._hypothesis(*XY, curved)
    original = nominal.camera_from_face

    def alternatives(degrees):
        proposals = []
        for sign in (-1, 1):
            rotation = pose_fixture.cv.Rodrigues(
                np.deg2rad([0., sign * degrees, 0.]),
            )[0]
            proposals.append(replace(nominal, camera_from_face=RigidFrameTransform(
                original.rotation @ rotation, original.translation_mm,
            )))
        return proposals

    metric = _solve(curved, [nominal, *alternatives(0.5)])
    assert metric is not None
    print(f"{curved=} pose orientation ±0.5deg: X envelope width {_width(metric):.6f} mm")
    assert _width(metric) == pytest.approx(0.372 if not curved else 0.342, abs=0.01)
    assert _solve(curved, [nominal, *alternatives(3)]) is None
