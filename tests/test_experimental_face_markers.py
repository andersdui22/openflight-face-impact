"""Controlled raster marker extraction; not real clubface recognition."""

import cv2 as cv
import numpy as np
import pytest

from openflight.camera.experimental_face_markers import extract_unlabelled_bright_markers


def _image():
    image = np.zeros((240, 320), dtype=np.uint8)
    for x, y in ((40, 45), (250, 50), (45, 190), (245, 185)):
        cv.circle(image, (x, y), 5, 255, -1)
    return image


def test_four_bright_synthetic_fiducials_detected_without_manual_pixel_inputs():
    observed = extract_unlabelled_bright_markers(_image())
    assert observed.image_shape == (240, 320)
    assert observed.centres_px.shape == (4, 2)
    np.testing.assert_allclose(
        observed.centres_px,
        [[40., 45.], [250., 50.], [245., 185.], [45., 190.]],
        atol=0.5,
    )
    assert observed.centres_px.flags.writeable is False


def test_missing_marker_fails_closed():
    image = _image()
    cv.circle(image, (40, 45), 6, 0, -1)
    with pytest.raises(ValueError, match="unexpected blob count"):
        extract_unlabelled_bright_markers(image)


def test_extra_marker_fails_closed():
    image = _image()
    cv.circle(image, (150, 120), 5, 255, -1)
    with pytest.raises(ValueError, match="unexpected blob count"):
        extract_unlabelled_bright_markers(image)


@pytest.mark.parametrize("image", [
    np.zeros((240, 320, 3), dtype=np.uint8),
    np.zeros((240, 320), dtype=np.float32),
    np.zeros((4, 4), dtype=np.uint8),
])
def test_unsupported_images_rejected(image):
    with pytest.raises(ValueError):
        extract_unlabelled_bright_markers(image)


def test_marker_association_uses_trusted_labelled_reference_not_image_sort_order():
    from openflight.camera.experimental_face_markers import associate_markers_with_reference

    observation = extract_unlabelled_bright_markers(_image())
    reference = np.array([
        [45., 190.], [40., 45.], [245., 185.], [250., 50.],
    ])
    matched = associate_markers_with_reference(
        observation, reference, max_distance_px=6.,
    )
    np.testing.assert_allclose(matched, reference, atol=0.5)
    assert matched.flags.writeable is False


def test_marker_association_rejects_wrong_reference_and_ambiguous_identity():
    from openflight.camera.experimental_face_markers import associate_markers_with_reference

    observation = extract_unlabelled_bright_markers(_image())
    with pytest.raises(ValueError, match="distance budget"):
        associate_markers_with_reference(
            observation, np.zeros((4, 2)), max_distance_px=6.,
        )
    reference = observation.centres_px.copy()
    reference[0] = (reference[0] + reference[1]) / 2
    reference[1] = reference[0]
    with pytest.raises(ValueError, match="ambiguous"):
        associate_markers_with_reference(
            observation, reference, max_distance_px=200.,
        )


@pytest.mark.parametrize(("minimum", "maximum"), [(0., 400.), (400., 5.), (5., float("inf"))])
def test_invalid_marker_area_limits_fail_before_extraction(minimum, maximum):
    with pytest.raises(ValueError, match="area bounds invalid"):
        extract_unlabelled_bright_markers(
            np.zeros((64, 64), dtype=np.uint8), min_area_px=minimum, max_area_px=maximum,
        )


def test_unlabelled_shapes_preserve_order_and_brightness():
    image = _image()
    result = extract_unlabelled_bright_markers(image, include_shapes=True)
    assert len(result.shapes) == len(result.centres_px) == 4
    for (x, y), shape in zip(result.centres_px, result.shapes):
        left, top, width, height = shape.bounds_px
        assert left <= x < left + width and top <= y < top + height
        assert shape.area_px2 > 0
        assert 220 < shape.peak_luma <= 255
        assert shape.elongation is not None and shape.elongation >= 1


def test_offline_markers_count_threshold_inclusive_pixels():
    from openflight.camera.experimental_face_markers import extract_offline_marker_components

    raster = np.zeros((24, 24), dtype=np.uint8)
    raster[10:13, 8:11] = 100
    raster[11, 10] = 110
    shape, = extract_offline_marker_components(raster, threshold=100, min_area_px=5, max_area_px=32)
    assert shape.area_px2 == 9
    assert shape.binary_centroid_px == (9, 11)
    assert shape.weighted_centroid_px[0] > 9
