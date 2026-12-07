"""Automatic checkerboard selection exercises exact synthetic recording payloads."""

from hashlib import sha256
from io import BytesIO

import numpy as np
import pytest
import test_checkerboard_calibration as reference

from openflight.camera.checkerboard_calibration import calibrate_checkerboard
from openflight.camera.real_shot_checkerboard_selection import suggest_recording_checkerboard_views

board_views = reference.board_views
render_board = reference.render_board


def _record(images, *, native=False):
    height, width = images[0].shape
    mode = {"pixel_format": "GRAY8", "height": height, "width": width}
    if native:
        mode.update(pixel_format="NV12", format=2, numerator=30, denominator=1)
    stream = BytesIO()
    frames = []
    for index, image in enumerate(images):
        payload = image.tobytes()
        if native:
            # Distinct chroma cannot turn duplicated luma into distinct calibration views.
            payload += bytes([index % 256]) * (width * height // 2)
        frames.append({
            "index": index * 2 + 5, "sha256": sha256(payload).hexdigest(),
            "offset": stream.tell(), "size": len(payload),
        })
        stream.write(payload)
    return stream, {"mode": mode, "frames": frames}


def test_selects_independent_and_reproducible_fit_and_held_out_views(board_views):
    stream, manifest = _record(board_views)
    expected = suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)
    assert len(expected.fit_frame_indexes) == 10
    assert len(expected.validation_frame_indexes) == 3
    assert not set(expected.fit_frame_indexes) & set(expected.validation_frame_indexes)
    assert expected.fit_scale_ratio > 1.15
    assert expected.fit_perspective_span > 0.035
    assert expected.distinct_projection_count == 13
    assert not expected.physically_validated
    manifest["frames"].reverse()
    assert suggest_recording_checkerboard_views(stream, manifest, reference.BOARD) == expected
    to_image = {2 * index + 5: image for index, image in enumerate(board_views)}
    optics = calibrate_checkerboard(
        reference.BOARD,
        [to_image[index] for index in expected.fit_frame_indexes],
        [to_image[index] for index in expected.validation_frame_indexes],
        max_validation_rms_px=1.0,
    )
    assert max(optics.validation_rms_px) < 1.0


def test_only_reads_bounded_evenly_sampled_payloads(board_views):
    images = [image for view in board_views for image in (view, view.copy())][:-1]
    stream, manifest = _record(images)
    skipped = manifest["frames"][1]
    stream.seek(skipped["offset"])
    stream.write(b"BAD")
    result = suggest_recording_checkerboard_views(stream, manifest, reference.BOARD, max_samples=13)
    assert result.sampled_frame_count == 13
    assert skipped["index"] not in result.fit_frame_indexes + result.validation_frame_indexes
    with pytest.raises(ValueError, match="SHA-256"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD, max_samples=14)


def test_deduplicates_distinct_nv12_payloads_containing_identical_luminance(board_views):
    stream, manifest = _record([board_views[0]] * 14, native=True)
    assert len({frame["sha256"] for frame in manifest["frames"]}) == 14
    with pytest.raises(ValueError, match="Only 1 geometrically distinct"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)


def test_rejects_near_identical_projected_boards_even_when_rasters_differ(board_views):
    variants = []
    for index in range(13):
        view = board_views[0].copy()
        view[:2, :2] = index
        variants.append(view)
    stream, manifest = _record(variants)
    with pytest.raises(ValueError, match="Only 1 geometrically distinct"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)


def test_rejects_no_visible_checkerboards(board_views):
    stream, manifest = _record([np.full_like(board_views[0], 150)] * 13)
    with pytest.raises(ValueError, match="Only 0 geometrically distinct"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)


def test_rejects_frontoparallel_motion_without_tilt(render_board):
    images = [
        render_board((0.0, 0.0, 0.0), (-215 + (index % 4) * 67, -110 + index * 9, 505 + 18 * index))
        for index in range(15)
    ]
    stream, manifest = _record(images)
    with pytest.raises(ValueError, match="more variation in size and perspective"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)


def test_requires_enough_frames_and_valid_sample_limits(board_views):
    stream, manifest = _record(board_views[:12])
    with pytest.raises(ValueError, match="fewer than 13"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)
    with pytest.raises(ValueError, match="sampling budget"):
        suggest_recording_checkerboard_views(stream, manifest, reference.BOARD, max_samples=200)


def test_automatic_recording_fit_retains_independent_views_and_candidate_hash(board_views):
    import json

    from openflight.camera.real_shot_calibration import fit_recording_calibration

    stream, manifest = _record(board_views, native=True)
    manifest.update(
        id="synthetic-optics-recording",
        source="native_camera_diagnostic",
        identity={"opened": "synthetic-device", "selected": "synthetic-device",
                  "status": "handle_match", "backend": "media_foundation"},
    )
    board = reference.BOARD
    data = {"columns": board.columns, "rows": board.rows, "square_size_mm": board.square_size_mm,
            "auto_select_views": True}
    result = fit_recording_calibration(stream, manifest, data)
    digest = result.pop("candidate_sha256")
    serialized = json.dumps(result, sort_keys=True, allow_nan=False, separators=(",", ":"))
    assert sha256(serialized.encode()).hexdigest() == digest
    assert len(result["fit_images"]) == 10 and len(result["validation_images"]) == 3
    assert not {row["sha256"] for row in result["fit_images"]} & {
        row["sha256"] for row in result["validation_images"]}
    assert max(result["optics"]["held_out_rms_px"]) < 1 and not result["physically_validated"]
    assert result["view_selection"]["physically_validated"] is False
    with pytest.raises(ValueError, match="not both"):
        fit_recording_calibration(stream, manifest, {**data, "fit_frames": [0]})


def test_suggests_three_fit_and_two_unassisted_check_frames_from_original_rasters(board_views):
    from openflight.camera.real_shot_checkerboard_selection import suggest_club_annotation_views

    # Exercise exact native NV12 and duplicate image content with different chroma.
    stream, manifest = _record([board_views[0], board_views[0], *board_views[1:8]], native=True)
    manifest["state"] = "complete"
    result = suggest_club_annotation_views(stream, manifest, reference.BOARD)
    fit, check = result["fit_views"], result["validation_views"]
    assert len(fit) == 3 and len(check) == 2
    supplemental = result["supplemental_fit_view"]
    assert len({row["frame_sha256"] for row in fit + check + [supplemental]}) == 6
    assert len({row["index"] for row in fit + check + [supplemental]}) == 6
    assert result["distinct_raster_count"] == 8
    for row in fit + check + [supplemental]:
        assert row["frame_sha256"] == next(
            entry["sha256"] for entry in manifest["frames"] if entry["index"] == row["index"]
        )
    assert not result["physically_validated"]
    manifest["frames"].reverse()
    assert suggest_club_annotation_views(stream, manifest, reference.BOARD) == result
    no_spare_stream, no_spare_manifest = _record(board_views[:5], native=True)
    no_spare_manifest["state"] = "complete"
    no_spare = suggest_club_annotation_views(no_spare_stream, no_spare_manifest, reference.BOARD)
    assert "supplemental_fit_view" not in no_spare


def test_club_plan_refuses_incomplete_or_repeated_checkerboard_views(board_views):
    from openflight.camera.real_shot_checkerboard_selection import suggest_club_annotation_views

    stream, manifest = _record([board_views[0]] * 7, native=True)
    with pytest.raises(ValueError, match="Finish"):
        suggest_club_annotation_views(stream, manifest, reference.BOARD)
    manifest["state"] = "complete"
    with pytest.raises(ValueError, match="Found 1 distinct"):
        suggest_club_annotation_views(stream, manifest, reference.BOARD)
    first = manifest["frames"][0]
    stream.seek(first["offset"])
    stream.write(b"BAD")
    with pytest.raises(ValueError, match="SHA-256"):
        suggest_club_annotation_views(stream, manifest, reference.BOARD)


@pytest.mark.parametrize("depth", [0.0, 9.0])
def test_guided_plan_supports_fit_and_independent_check_of_known_marker_geometry(
    render_board, depth, monkeypatch, tmp_path,
):
    import json

    import cv2 as cv

    from openflight.camera import continuous_recording_routes as routes
    from openflight.camera.real_shot_board_annotation import assist_recording_board_annotation
    from openflight.camera.real_shot_multiview_calibration import fit_recording_multiview_markers

    poses = (
        ((-0.35, 0.29, 0.04), (-226, -96, 520)),
        ((0.30, -0.33, 0.12), (25, -115, 465)),
        ((0.26, 0.38, -0.13), (-213, -20, 510)),
        ((-0.31, -0.27, 0.08), (25, -38, 550)),
        ((0.45, 0.12, -0.05), (-110, -101, 365)),
        ((-0.28, 0.40, -0.10), (-89, -83, 425)),
        ((0.18, -0.47, 0.22), (-146, -126, 500)),
    )
    wanted = np.array([[24, 24, depth], [80, 28, depth], [97, 60, depth], [31, 64, depth]])
    if depth:
        wanted = np.vstack((wanted, [61, 58, 2 * depth]))
    stream, manifest = _record([render_board(*pose) for pose in poses], native=True)
    manifest.update(state="complete", id="club", identity={"opened": "test-camera"},
                    source="native_camera_diagnostic")
    raw = json.dumps({
        "schema": "openflight-real-shot-calibration-candidate-v1",
        "recording_id": "separate-optics", "camera_identity": "test-camera", "mode": manifest["mode"],
        "board": {"columns": reference.BOARD.columns, "rows": reference.BOARD.rows,
                  "square_size_mm": reference.BOARD.square_size_mm},
        "optics": {"camera_matrix": reference.MATRIX.tolist(), "distortion": reference.DISTORTION.tolist(),
                   "fit_rms_px": 0.1, "held_out_rms_px": [0.1, 0.1, 0.1]},
    })

    original = stream.getvalue()
    (tmp_path / "frames.bin").write_bytes(original)
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(routes, "_select", lambda _, __: tmp_path)
    monkeypatch.setattr(routes, "_load_index", lambda _: manifest)
    request = {"id": "club", "rigid_board_attachment_confirmed": True, "optics_candidate_json": raw}
    action = "multiview-suggest-views"
    assert routes.recording_action(action, None, request, physical_authorized=False)[1] == 403
    with pytest.raises(ValueError, match="rigidly attached"):
        routes.recording_action(action, None, {"id": "club"}, physical_authorized=True)
    plan = routes.recording_action(action, None, request, physical_authorized=True)
    assert plan["board_direction_precheck"]["basis"] == "unconfirmed_board_center_only"
    marker_plan = routes.recording_action(
        action, None, {**request, "prefer_visible_marker_anchor": True},
        physical_authorized=True,
    )
    assert marker_plan["fit_anchor_precheck"]["basis"] == "unlabelled_component_hint"
    assert marker_plan["validation_views"] == plan["validation_views"]
    for bad in ({"prefer_visible_marker_anchor": "true"},
                {"prefer_visible_marker_anchor": True, "named_club_review": {}}):
        with pytest.raises(ValueError, match="new marker fitting plan"):
            routes.recording_action(action, None, {**request, **bad}, physical_authorized=True)
    incompatible = json.loads(raw)
    incompatible["camera_identity"] = "other-camera"
    with pytest.raises(ValueError, match="camera"):
        routes.recording_action(
            action, None, {**request, "optics_candidate_json": json.dumps(incompatible)},
            physical_authorized=True,
        )
    assert (tmp_path / "frames.bin").read_bytes() == original

    def annotated(entry):
        index = entry["index"]
        rotation, translation = (np.array(vector, dtype=float) for vector in poses[(index - 5) // 2])
        lens = (rotation, translation, reference.MATRIX, reference.DISTORTION)
        oracle, _ = cv.projectPoints(reference.BOARD.object_points(), *lens)
        dots, _ = cv.projectPoints(wanted, *lens)
        detections = assist_recording_board_annotation(stream, manifest, {"index": index, "optics_candidate_json": raw})
        # The fixture knows the physical board origin; production still requires the operator to identify it.
        ordered = min(detections["board_choices"],
                      key=lambda row: np.linalg.norm(np.asarray(row["board_pixels_px"]) - oracle.reshape(-1, 2)))
        assert np.linalg.norm(np.asarray(ordered["board_pixels_px"]) - oracle.reshape(-1, 2)) < 8
        return {**entry, "board_pixels_px": ordered["board_pixels_px"],
                "marker_pixels_px": {chr(65 + i): dot.tolist() for i, dot in enumerate(dots.reshape(-1, 2))}}

    annotations = {role: [annotated(entry) for entry in plan[role]] for role in ("fit_views", "validation_views")}
    result = fit_recording_multiview_markers(stream, manifest, {"rigid_board_attachment_confirmed": True,
                                              "optics_candidate_json": raw, "annotations": annotations})
    assert np.max(np.abs(np.asarray(result["geometry"]["marker_xyz_board_mm"]) - wanted)) < 1
    assert not result["metric_impact_ready"] and not result["physically_validated"]


@pytest.mark.parametrize("motion, expected", [
    ("rotation", "more_sideways_separation_needed"),
    ("translated", "board_direction_separation_seen"),
    ("corner_error", "unavailable"),
])
def test_board_view_precheck_distinguishes_rotation_from_baseline(motion, expected):
    from test_real_shot_multiview_calibration import BOARD, CAMERA, SIZE, cv

    from openflight.camera.real_shot_checkerboard_selection import (
        _board_direction_precheck,
        _projection,
    )

    points = BOARD.object_points().astype(float)
    board_center = points.mean(axis=0)
    views = []
    for index, rotation in enumerate(((.05, .01, .05), (-.10, .12, -.10), (.14, -.13, .13))):
        matrix = cv.Rodrigues(np.array(rotation))[0]
        offset = (index * 40. if motion == "translated" else 0., 0., -430.)
        origin = board_center + offset
        pixels = cv.projectPoints(
            points, np.array(rotation), -(matrix @ origin), CAMERA.camera_matrix, CAMERA.distortion,
        )[0].reshape(-1, 2)
        if index == 1:
            pixels = pixels.reshape(BOARD.rows, BOARD.columns, 2)[:, ::-1].reshape(-1, 2)
            if motion == "corner_error":
                pixels[10] += (19, 13)
        view = _projection(index, pixels, BOARD, SIZE)
        assert view is not None
        views.append(view)
    report = _board_direction_precheck(views, BOARD, CAMERA)
    assert report["status"] == expected
    assert report["basis"] == "unconfirmed_board_center_only"
    assert report["physically_validated"] is False


def test_square_board_axis_swap_cannot_manufacture_direction_separation():
    from test_real_shot_multiview_calibration import CAMERA, SIZE, cv

    from openflight.camera.checkerboard_calibration import Checkerboard
    from openflight.camera.real_shot_checkerboard_selection import (
        _board_direction_precheck,
        _projection,
    )

    board = Checkerboard(5, 5, 18.)
    points = board.object_points().astype(float)
    origin = points.mean(axis=0) + (74., 17., -450.)
    views = []
    for index, rotation in enumerate(((.08, .02, .10), (-.12, .09, -.12), (.10, -.11, .13))):
        matrix = cv.Rodrigues(np.array(rotation))[0]
        pixels = cv.projectPoints(
            points, np.array(rotation), -(matrix @ origin), CAMERA.camera_matrix, CAMERA.distortion,
        )[0].reshape(board.rows, board.columns, 2)
        if index == 1:
            pixels = pixels.transpose(1, 0, 2)[::-1]
        view = _projection(index, pixels.reshape(-1, 2), board, SIZE)
        assert view is not None
        views.append(view)
    report = _board_direction_precheck(views, board, CAMERA)
    assert report["status"] == "more_sideways_separation_needed"


@pytest.mark.parametrize("spare_kind", ["good", "clipped", "already_fit", "unknown_optics"])
def test_club_plan_can_reuse_a_stronger_fitting_frame_without_changing_checks(
    render_board, spare_kind,
):
    from dataclasses import replace

    import cv2 as cv

    from openflight.camera.checkerboard_calibration import CheckerboardCalibration
    from openflight.camera.real_shot_checkerboard_selection import suggest_club_annotation_views

    board = reference.BOARD
    calibration = CheckerboardCalibration(reference.SIZE, reference.MATRIX, reference.DISTORTION,
                                          .12, (.2, .15, .16))
    center = board.object_points().astype(float).mean(axis=0)

    def image(rotation, lateral=0.):
        rotation = np.array(rotation)
        origin = center + (lateral, 0., -460.)
        return render_board(rotation, -(cv.Rodrigues(rotation)[0] @ origin))

    rotations = ((.04, -.10, .02), (.04, .10, -.01), (-.10, -.05, -.2), (.07, .08, .23),
                 (.09, -.08, -.13), (-.05, .05, .12), (.02, .02, -.35))
    images = [image(rotation) for rotation in rotations]
    alternate_angle = -.12 if spare_kind == "already_fit" else 0.
    spare = image((0., np.arctan2(48., 460.), alternate_angle), 48.)
    if spare_kind == "clipped":
        spare[:, spare.shape[1] // 2:] = 150
    images.append(spare)
    if spare_kind != "already_fit":
        # A stronger translated view that happens to be reserved for checking
        # must not be used, even though its pose is attractive.
        images.append(image((0., np.arctan2(68., 460.), .14), 68.))
    if spare_kind == "unknown_optics":
        calibration = replace(calibration, image_size=(320, 240))
    stream, manifest = _record(images, native=True)
    manifest["state"] = "complete"
    initial = suggest_club_annotation_views(stream, manifest, board)
    plan = suggest_club_annotation_views(stream, manifest, board, calibration=calibration)
    assert plan["validation_views"] == initial["validation_views"]
    fit_ids = [row["index"] for row in plan["fit_views"]]
    if spare_kind == "good":
        assert [row["index"] for row in initial["fit_views"]] == [9, 13, 15]
        assert [row["index"] for row in initial["validation_views"]] == [7, 21]
        assert fit_ids == [9, 13, 19]
        assert plan["board_direction_precheck"]["status"] == "board_direction_separation_seen"
        assert plan["board_direction_precheck"]["fit_frame_reselected"] is True
        receipt = next(row for row in manifest["frames"] if row["index"] == 19)
        assert next(row for row in plan["fit_views"] if row["index"] == 19)["frame_sha256"] == receipt["sha256"]
        manifest["frames"].reverse()
        assert suggest_club_annotation_views(stream, manifest, board, calibration=calibration) == plan
        stream.seek(receipt["offset"])
        stream.write(b"bad")
        with pytest.raises(ValueError, match="SHA-256"):
            suggest_club_annotation_views(stream, manifest, board, calibration=calibration)
    else:
        assert plan["fit_views"] == initial["fit_views"]
        if spare_kind == "unknown_optics":
            assert "board_direction_precheck" not in plan
        else:
            assert "fit_frame_reselected" not in plan["board_direction_precheck"]


@pytest.mark.parametrize("ambiguous", [False, True])
def test_marker_hint_changes_only_first_fit_order_not_checks(board_views, ambiguous):
    from openflight.camera.real_shot_checkerboard_selection import suggest_club_annotation_views

    originals = [np.copy(image) for image in board_views[:8]]
    stream, manifest = _record(originals, native=True)
    manifest["state"] = "complete"
    seed = suggest_club_annotation_views(stream, manifest, reference.BOARD)
    indexes = [row["index"] for row in seed["fit_views"]]
    for index in indexes[1:] if ambiguous else indexes[1:2]:
        image = originals[(index - 5) // 2]
        image[5:25, 4:77] = 35
        for x in (13, 30, 47, 64):
            image[12:15, x-1:x+2] = 250
    stream, manifest = _record(originals, native=True)
    manifest["state"] = "complete"
    baseline = suggest_club_annotation_views(stream, manifest, reference.BOARD)
    verified = suggest_club_annotation_views(
        stream, manifest, reference.BOARD, prefer_visible_marker_anchor=True,
    )
    assert baseline["validation_views"] == verified["validation_views"]
    assert baseline["supplemental_fit_view"] == verified["supplemental_fit_view"]
    assert baseline["fit_views"] == sorted(verified["fit_views"], key=baseline["fit_views"].index)
    assert baseline["fit_views"][0]["index"] == indexes[0]
    hint = verified["fit_anchor_precheck"]
    assert hint["basis"] == "unlabelled_component_hint" and not hint["physically_validated"]
    assert "labels" not in hint and "pixels" not in hint
    if ambiguous:
        assert baseline["fit_views"] == verified["fit_views"]
        assert hint["status"] == "no_unique_hint"
    else:
        assert verified["fit_views"][0]["index"] == indexes[1]
        assert hint["status"] == "first_fit_hint" and hint["candidate_count"] == 4
    first = verified["fit_views"][0]
    assert first["frame_sha256"] == next(
        entry["sha256"] for entry in manifest["frames"] if entry["index"] == first["index"]
    )


def test_sideways_precheck_can_replace_the_middle_fit_view_and_keep_the_anchor():
    from test_real_shot_multiview_calibration import BOARD, CAMERA, SIZE, cv

    from openflight.camera.real_shot_checkerboard_selection import (
        _board_direction_precheck,
        _projection,
    )

    points = BOARD.object_points().astype(float)
    board_center = points.mean(axis=0)
    views = []
    for index, degrees in enumerate((2., 4., 6., .8)):
        tilt = np.deg2rad(degrees)
        origin = board_center + 460 * np.array([np.sin(tilt), 0., -np.cos(tilt)])
        rotation = np.array([.08, tilt, .01 * index])
        matrix = cv.Rodrigues(rotation)[0]
        pixels = cv.projectPoints(
            points, rotation, -(matrix @ origin), CAMERA.camera_matrix, CAMERA.distortion,
        )[0].reshape(-1, 2)
        view = _projection(index, pixels, BOARD, SIZE)
        assert view is not None
        views.append(view)
    report = _board_direction_precheck(views[:3], BOARD, CAMERA, spares=views[3:])
    assert report == {
        "basis": "unconfirmed_board_center_only",
        "physically_validated": False,
        "status": "board_direction_separation_seen",
        "fit_frame_reselected": True,
        "alternate_fitting_index": 3,
        "replaced_fitting_index": 1,
    }


def test_optics_selection_can_use_an_unused_original_without_moving_the_check_split(render_board):
    poses = (
        ((-0.058897, -0.050923, 0.11052), (-176.0029, -122.4825, 541.5198)),
        ((0.036899, 0.019793, -0.107093), (-157.5089, -72.151, 443.3777)),
        ((-0.0472, -0.033027, -0.185599), (-149.1013, -48.5816, 484.2401)),
        ((-0.06191, 0.004401, 0.110129), (-55.8589, -120.565, 477.2997)),
        ((-0.058396, -0.042924, 0.124655), (-178.9647, -95.735, 531.3901)),
        ((-0.00941, -0.032813, 0.161298), (-127.2915, -115.2622, 471.4101)),
        ((-0.024657, 0.039659, 0.028633), (-3.0229, -101.0546, 451.199)),
        ((0.069555, 0.011031, 0.162737), (-15.6455, -82.9222, 515.8562)),
        ((-0.014033, -0.003983, 0.079552), (-229.7176, -13.6337, 466.2247)),
        ((-0.068514, 0.041604, 0.171512), (-120.6303, -111.9443, 519.7824)),
        ((-0.014666, 0.041716, -0.181804), (-167.8794, -23.3935, 434.1761)),
        ((-0.040565, 0.019888, 0.058974), (-88.9253, -101.189, 450.7324)),
        ((0.171871, 0.100123, 0.122827), (-41.2358, -113.9864, 506.8879)),
        ((0.128431, 0.011211, 0.016956), (-110.6796, -77.5349, 538.8606)),
        ((0.228293, -0.131252, 0.175963), (4.5691, -118.5043, 477.0314)),
        ((-0.042425, 0.054674, -0.180779), (-157.4614, -108.4354, 545.3711)),
    )
    images = [render_board(*pose) for pose in poses]
    stream, manifest = _record(images, native=True)
    result = suggest_recording_checkerboard_views(stream, manifest, reference.BOARD)
    assert len(result.fit_frame_indexes) == 10
    assert result.validation_frame_indexes == (13, 23, 35)
    assert 33 in result.fit_frame_indexes
    by_index = dict(zip((entry["index"] for entry in manifest["frames"]), images, strict=True))
    fitted = calibrate_checkerboard(
        reference.BOARD,
        [by_index[index] for index in result.fit_frame_indexes],
        [by_index[index] for index in result.validation_frame_indexes],
        max_validation_rms_px=1.0,
    )
    assert max(fitted.validation_rms_px) < 1.0
    assert not set(result.fit_frame_indexes) & set(result.validation_frame_indexes)
    assert result.fit_scale_ratio >= 1.15 and result.fit_perspective_span >= .035
    assert not result.physically_validated


def test_club_anchor_precheck_counts_clutter_only_outside_the_detected_board():
    from openflight.camera.real_shot_checkerboard_selection import (
        _marker_like_components_outside_board,
        _projection,
    )
    from openflight.camera.real_shot_recorded_correspondence import _candidate_pixels

    board = reference.BOARD
    pixels = np.array([(35 + c * 12, 35 + r * 12) for r in range(board.rows) for c in range(board.columns)])
    view = _projection(0, pixels, board, (200, 190))
    image = np.full((190, 200), 20, dtype=np.uint8)
    for x, y in pixels[:14]:
        image[y-1:y+2, x-1:x+2] = 250
    for x in (20, 45, 70, 95):
        image[159:162, x-1:x+2] = 250

    with pytest.raises(ValueError, match="Too many competing reflections"):
        _candidate_pixels(image, 100)
    assert _marker_like_components_outside_board(image, view, board) == 4

    for x in range(10, 140, 10):
        image[173:176, x-1:x+2] = 250
    assert _marker_like_components_outside_board(image, view, board) is None


def test_club_plan_skips_a_real_ippe_ambiguity_before_requesting_dots(render_board, board_views):
    from openflight.camera.checkerboard_calibration import CheckerboardCalibration
    from openflight.camera.real_shot_checkerboard_selection import suggest_club_annotation_views
    from openflight.camera.real_shot_multiview_calibration import _board_pose, _Evidence

    board = reference.BOARD
    camera = CheckerboardCalibration(reference.SIZE, reference.MATRIX, reference.DISTORTION,
                                       .12, (.2, .15, .16))
    ambiguous = render_board((.12, .19, .09), (-100, 30, 1250))
    ok, corners = reference.cv.findChessboardCornersSB(ambiguous, (board.columns, board.rows))
    assert ok
    with pytest.raises(ValueError, match="checkerboard pose is ambiguous"):
        _board_pose(reference.cv, board.object_points().astype(float),
                    corners.reshape(-1, 2).astype(float), _Evidence(camera, board, 1., 2., 5.))
    stream, manifest = _record([ambiguous, *board_views[:5]], native=True)
    manifest["state"] = "complete"
    result = suggest_club_annotation_views(stream, manifest, board, calibration=camera)
    assert {row["index"] for row in result["fit_views"] + result["validation_views"]} == {7, 9, 11, 13, 15}
    assert "supplemental_fit_view" not in result
    assert result["pose_precheck"]["rejected_views"][0]["index"] == 5
    assert "ambiguous" in result["pose_precheck"]["rejected_views"][0]["reason"]


def test_recheck_keeps_good_fit_and_check_annotations_and_replaces_bad_roles(render_board, board_views):
    from openflight.camera.checkerboard_calibration import CheckerboardCalibration
    from openflight.camera.real_shot_checkerboard_selection import suggest_club_annotation_views
    from openflight.camera.real_shot_multiview_calibration import (
        RegisteredMarkerView,
        calibrate_multiview_markers,
    )

    board = reference.BOARD
    camera = CheckerboardCalibration(reference.SIZE, reference.MATRIX, reference.DISTORTION,
                                       .12, (.2, .15, .16))
    images = [render_board((.12, .19, .09), (-100, 30, 1250)), *board_views[:7],
              render_board((-.28, .19, .09), (-100, 30, 1250))]
    stream, manifest = _record(images, native=True)
    manifest["state"] = "complete"

    def annotation(i):
        frame = manifest["frames"][i]
        ok, corners = reference.cv.findChessboardCornersSB(images[i], (board.columns, board.rows))
        assert ok
        return {"index": frame["index"], "frame_sha256": frame["sha256"],
                "board_pixels_px": corners.reshape(-1, 2).tolist(), "marker_pixels_px": {"A": [90., 90.]}}

    bad_fit, bad_check = annotation(0), annotation(8)
    old = {"fit_views": [bad_fit, annotation(1), annotation(2)],
           "validation_views": [annotation(3), bad_check]}
    result = suggest_club_annotation_views(stream, manifest, board, calibration=camera, repair=old)
    assert result["retained"] == {"fit_views": [7, 9], "validation_views": [11]}
    assert result["pose_precheck"]["additional_views_needed"] == 0
    assert {row["index"]: row["role"] for row in result["pose_precheck"]["rejected_views"]} == {
        5: "fit_views", 21: "validation_views",
    }
    selected = result["fit_views"] + result["validation_views"]
    assert len({row["frame_sha256"] for row in selected}) == 5
    assert {row["index"] for row in selected}.isdisjoint({5, 21})
    assert result["fit_views"][:2] == [{k: row[k] for k in ("index", "frame_sha256")} for row in old["fit_views"][1:]]
    assert result["validation_views"][0]["index"] == 11
    invalid = RegisteredMarkerView("21", reference.SIZE, np.array(bad_check["board_pixels_px"]), {"A": (90., 90.)})
    valid = [RegisteredMarkerView(str(entry["index"]), reference.SIZE, np.array(entry["board_pixels_px"]),
                                  {"A": (90., 90.)})
             for entry in [annotation(1), annotation(2), annotation(4), annotation(3)]]
    with pytest.raises(ValueError, match="Frame 21: checkerboard pose is ambiguous"):
        calibrate_multiview_markers(camera, board, valid[:3], [valid[3], invalid],
                                    max_board_rms_px=1.0, max_marker_error_px=2.0, min_ray_angle_deg=5.0)
    replacement = suggest_club_annotation_views(
        stream, manifest, board, calibration=camera, repair=old, replace_index=11,
    )
    assert replacement["retained"] == {"fit_views": [7, 9], "validation_views": []}
    assert all(row["index"] != 11 for row in replacement["fit_views"] + replacement["validation_views"])
    assert any(row["index"] == 11 and "Operator requested" in row["reason"]
               for row in replacement["pose_precheck"]["rejected_views"])
    with pytest.raises(ValueError, match="existing annotated frame"):
        suggest_club_annotation_views(stream, manifest, board, calibration=camera, repair=old, replace_index=100)
