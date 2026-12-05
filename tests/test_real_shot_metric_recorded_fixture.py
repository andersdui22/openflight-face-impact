"""Exercise the shipped contact-review endpoint with known rendered evidence."""

import json
from dataclasses import asdict
from hashlib import sha256

import cv2 as cv
import numpy as np
import pytest
import test_real_shot_metric as metric_fixture
from test_real_shot_metric_history import local_review  # noqa: F401
from test_real_shot_metric_sensitivity import XY, _scene


def _render_endpoint(endpoint):
    image = np.full((480, 640), 20, dtype=np.uint8)
    rim = np.asarray(endpoint["silhouette_rim_px"])
    polygon = rim.astype(np.float32)
    cv.fillPoly(image, [np.rint(16 * rim).astype(np.int32)], 168, shift=4)
    visible = []
    for marker in endpoint["markers"]:
        xy = marker["xy_px"]
        if cv.pointPolygonTest(polygon, tuple(xy), measureDist=True) >= -4:
            continue
        cv.circle(image, tuple(np.rint(16 * np.asarray(xy)).astype(int)), 40, 255, -1, shift=4)
        visible.append(marker)
    endpoint["markers"] = visible
    assert len(visible) >= 4
    return image.tobytes() + bytes([128]) * (image.size // 2)


@pytest.mark.parametrize("curved", (False, True))
def test_rendered_driver_or_iron_review_is_calibrated_input_estimate(local_review, curved):  # noqa: F811
    _, path, call, request = local_review
    manifest, evidence = _scene(curved, rotate_delta=np.deg2rad(4), ball_step_mm=8.0)
    evidence = {
        **request["evidence"], **evidence,
        "face": asdict(metric_fixture._face(curved)), "tangency_tolerance_mm": 0.25,
    }
    evidence.pop("hypotheses")
    evidence["departure_bracket_indexes"] = [0, 1]
    endpoints = evidence["bound_image_evidence"]["endpoints"]
    assert np.linalg.norm(
        np.mean(endpoints[0]["silhouette_rim_px"], axis=0)
        - np.mean(endpoints[1]["silhouette_rim_px"], axis=0)
    ) > 8.0
    for index, end in enumerate(endpoints):
        end["index"] = index
    payloads = [_render_endpoint(endpoint) for endpoint in endpoints]
    hashes = [sha256(payload).hexdigest() for payload in payloads]
    assert hashes[0] != hashes[1]
    evidence["frame_sha256"] = hashes
    metadata_path = path / "recording.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata_path.write_text(json.dumps({**metadata, **manifest}), encoding="utf-8")
    (path / "frames.bin").write_bytes(b"".join(payloads))
    (path / "frames.jsonl").write_text("".join(
        json.dumps({"index": index, "sha256": digest, "size": len(payload), "offset": index * len(payload)}) + "\n"
        for index, (digest, payload) in enumerate(zip(hashes, payloads))
    ), encoding="utf-8")

    answer = call("continuous-impact-review", {**request, "evidence": evidence})
    assert answer.status_code == 200, answer.json
    result = answer.json
    assert result["status"] == "calibrated_input_estimate"
    assert result["hypothesis_method"] == "bound_marker_and_silhouette_interpolation"
    assert not result["physically_validated"] and not result["sensor_contact_time_known"]
    assert result["archived"] and result["impact"]["hypothesis_count"] == 3
    assert [result["impact"]["x_mm"], result["impact"]["y_mm"]] == pytest.approx(XY, abs=1e-4)
    assert call("continuous-metric-history").json["shots"][0]["shot_id"] == result["shot_id"]

    endpoints[0]["ball_pixel_evidence"] = "ir_highlight"
    rejected = call("continuous-impact-review", {**request, "evidence": evidence})
    assert rejected.status_code == 422 and "observed optical silhouette" in rejected.json["error"]
    assert len(call("continuous-metric-history").json["shots"]) == 1
