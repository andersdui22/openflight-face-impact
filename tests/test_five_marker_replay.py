"""Allow five original visual candidates without changing the legacy four-label reference."""

import json
from hashlib import sha256

import cv2 as cv
import numpy as np
from test_real_shot_metric_history import local_review  # noqa: F401


def test_five_visible_dots_in_saved_replay_view_and_analysis(local_review):  # noqa: F811
    _, path, call, initial = local_review
    mode = {"width": 160, "height": 120, "pixel_format": "GRAY8"}
    metadata_path = path / "recording.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata_path.write_text(
        json.dumps({**metadata, "mode": mode, "app_sha": "a" * 40}), encoding="utf-8"
    )
    image = np.zeros((120, 160), np.uint8)
    for position in [(45, 37), (100, 39), (46, 70), (104, 76), (76, 29)]:
        cv.circle(image, position, 2, 255, -1)  # pylint: disable=no-member
    raster = image.tobytes()
    (path / "frames.bin").write_bytes(raster)
    (path / "frames.jsonl").write_text(
        json.dumps(
            {
                "index": 0,
                "offset": 0,
                "size": len(raster),
                "sha256": sha256(raster).hexdigest(),
                "host_timestamp_ns": 10,
                "driver_sample": None,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    options = {"id": initial["id"], "threshold": 100, "marker_count": 5}
    image_reply = call("continuous-frame", {**options, "index": 0, "view": "markers"})
    assert image_reply.status_code == 200 and image_reply.mimetype == "image/png"
    assert image_reply.headers["X-OpenFlight-Replay-Diagnostic"] == "5 unlabelled bright candidates"
    analysis_reply = call("continuous-analyze", {**options, "minimum_area": 200})
    assert analysis_reply.status_code == 200, analysis_reply.json
    result = analysis_reply.json
    assert result["expected_markers"] == 5
    assert result["marker_candidate_histogram"]["5"] == 1
    assert len(result["frames"][0]["marker_candidates"]) == 5
    assert result["real_shot_tracking"]["physically_validated"] is False
    old_label = call("continuous-analyze", {**options, "minimum_area": 200, "marker_reference": {}})
    assert old_label.status_code == 422 and "four expected markers" in old_label.json["error"]
