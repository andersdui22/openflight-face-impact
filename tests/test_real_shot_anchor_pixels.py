"""Original hash-bound reflected components without assigning identities."""

import io
from hashlib import sha256

import numpy as np
import pytest

from openflight.camera import continuous_recording_routes as routes
from openflight.camera.real_shot_recorded_correspondence import suggest_unlabelled_anchor_pixels


def _scene(count):
    image = np.full((100, 160), 35, np.uint8)
    centers = [(12 + 19 * (i % 7), 20 + 30 * (i // 7)) for i in range(count)]
    for x, y in centers:
        image[y - 1:y + 2, x - 1:x + 2] = 190
    raw = image.tobytes() + bytes([128]) * (image.size // 2)
    receipt = {"index": 20, "sha256": sha256(raw).hexdigest(), "offset": 6, "size": len(raw)}
    manifest = {
        "source": "native_camera_diagnostic", "frames": [receipt],
        "mode": {"width": 160, "height": 100, "pixel_format": "NV12", "numerator": 210, "denominator": 1, "format": 2},
    }
    request = {"frame": {"index": 20, "frame_sha256": receipt["sha256"]}}
    return io.BytesIO(b"prefix" + raw), manifest, request, centers


@pytest.mark.parametrize("count", (0, 4, 5))
def test_visible_candidates_share_original_coordinates_but_not_labels(count):
    stream, manifest, request, centers = _scene(count)
    original = stream.getvalue()
    result = suggest_unlabelled_anchor_pixels(stream, manifest, request)
    assert result["image_size"] == [160, 100]
    assert result["frame_sha256"] == request["frame"]["frame_sha256"]
    assert result["evidence_class"] == "visible_candidate_requires_review"
    assert sorted(map(tuple, result["unlabelled_pixels_px"])) == sorted(centers)
    assert "labels" not in result
    assert stream.getvalue() == original


@pytest.mark.parametrize("failure,reason", [
    ("clutter", "Too many competing"),
    ("hash", "original payload hash"),
    ("bytes", "SHA-256"),
    ("threshold", "between 1 and 254"),
])
def test_withholds_instead_of_inventing_a_reflection_sample(failure, reason):
    stream, manifest, request, _ = _scene(13 if failure == "clutter" else 4)
    if failure == "hash":
        request["frame"]["frame_sha256"] = "0" * 64
    elif failure == "bytes":
        stream.seek(7)
        stream.write(b"BAD")
    elif failure == "threshold":
        request["marker_threshold"] = True
    with pytest.raises(ValueError, match=reason):
        suggest_unlabelled_anchor_pixels(stream, manifest, request)


def test_native_recording_route_preserves_authorization_and_original(tmp_path, monkeypatch):
    stream, manifest, request, centers = _scene(4)
    frames = tmp_path / "frames.bin"
    frames.write_bytes(stream.getvalue())
    monkeypatch.setattr(routes, "_root", lambda: tmp_path)
    monkeypatch.setattr(routes, "_select", lambda _, __: tmp_path)
    monkeypatch.setattr(routes, "_load_index", lambda _: manifest)
    action = "multiview-marker-anchor-pixels"
    assert routes.recording_action(action, None, request, physical_authorized=False)[1] == 403
    result, status, headers = routes.recording_action(action, None, request, physical_authorized=True)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    assert sorted(map(tuple, result["unlabelled_pixels_px"])) == sorted(centers)
    assert frames.read_bytes() == stream.getvalue()


def test_anchor_refines_only_qualified_lobes_and_preserves_candidate_provenance():
    stream, manifest, request, _ = _scene(0)
    expected = (44.27, 38.41)
    yy, xx = np.indices((100, 160))
    image = np.full((100, 160), 35.0)
    image += 190 * np.exp(-0.5 * ((xx - expected[0])**2 + (yy - expected[1])**2) / 1.15**2)
    image[38:41, 101:104] = 255
    luma = np.rint(image).astype(np.uint8)
    raw = luma.tobytes() + bytes([128]) * (luma.size // 2)
    manifest["frames"][0]["sha256"] = sha256(raw).hexdigest()
    request["frame"]["frame_sha256"] = manifest["frames"][0]["sha256"]
    stream = io.BytesIO(stream.getvalue()[:6] + raw)
    original = stream.getvalue()

    result = suggest_unlabelled_anchor_pixels(stream, manifest, request)
    assert len(result["unlabelled_pixels_px"]) == 2
    pairs = sorted(zip(result["unlabelled_pixels_px"], result["localization_basis"], strict=True))
    assert pairs[0][0] == pytest.approx(expected, abs=0.025)
    assert pairs[0][1] == "original_luma_subpixel_candidate"
    assert pairs[1] == ([102., 39.], "component_weighted_centroid")
    assert result["evidence_class"] == "visible_candidate_requires_review"
    assert "labels" not in result
    assert stream.getvalue() == original


def test_anchor_localizes_clipped_lobe_using_unclipped_original_wings_only():
    stream, manifest, request, _ = _scene(0)
    fraction = (44.31, 38.67)
    yy, xx = np.indices((100, 160))
    image = 35 + 360 * np.exp(-0.5 * ((xx-fraction[0])**2 + (yy-fraction[1])**2) / 1.15**2)
    image[34:44, 99:109] = 255
    luma = np.clip(np.rint(image), 0, 255).astype(np.uint8)
    raw = luma.tobytes() + bytes([128]) * (luma.size // 2)
    manifest["frames"][0]["sha256"] = sha256(raw).hexdigest()
    request["frame"]["frame_sha256"] = manifest["frames"][0]["sha256"]
    stream = io.BytesIO(stream.getvalue()[:6] + raw)
    before = stream.getvalue()
    result = suggest_unlabelled_anchor_pixels(stream, manifest, request)
    assert len(result["unlabelled_pixels_px"]) == 1
    assert result["unlabelled_pixels_px"][0] == pytest.approx(fraction, abs=.03)
    assert result["localization_basis"] == ["clipped_luma_wings_subpixel_candidate"]
    assert stream.getvalue() == before and "labels" not in result
