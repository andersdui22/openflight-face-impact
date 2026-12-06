"""Compare production detection and a shadow subpixel fit on selected NV12 frames."""

import argparse
import json
from hashlib import sha256
from zipfile import ZipFile

import numpy as np

from openflight.camera.real_shot_tracking import _marker_observations, _shot_ball
from openflight.camera.subpixel_marker import refine_observed_marker

# pylint: disable=protected-access


def _review_rows(archive, manifest, indices, settings):
    mode = manifest["mode"]
    if mode["pixel_format"] != "NV12":
        raise ValueError("This comparison expects original NV12 frames")
    width, height = mode["width"], mode["height"]
    entries = {row["index"]: row for row in manifest["frames"]}
    for index in indices:
        row = entries[index]
        raw = archive.read(row["file"])
        if len(raw) != width * height * 3 // 2 or sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError(f"Original unpadded frame bytes do not match at index {index}")
        image = np.frombuffer(raw, dtype=np.uint8, count=width * height).reshape(height, width)
        ball, _ = _shot_ball(image, settings.ball_level, settings.ball_area)
        _, dots = _marker_observations(image, ball, settings.marker_level, use_profile=True)
        for seed in dots or ():
            x, y = map(round, seed)
            patch = image[max(0, y-3):y+4, max(0, x-3):x+4]
            candidate = refine_observed_marker(image, seed)
            censored = refine_observed_marker(image, seed, allow_censored_core=True)
            yield {
                "frame_index": index,
                "detected_center_px": seed,
                "fitted_candidate_px": candidate,
                "censored_core_candidate_px": censored,
                "local_7x7_pixels_at_or_above_250": int(np.count_nonzero(patch >= 250)),
                "physically_validated": False,
            }


def main():
    """Write JSON Lines; identifiers and coordinates are not physical ground truth."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("indexes", nargs="+", type=int)
    parser.add_argument("--ball-level", type=int, default=220)
    parser.add_argument("--ball-area", type=int, default=200)
    parser.add_argument("--marker-level", type=int, default=100)
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        manifest = json.loads(archive.read("recording.json"))
        for row in _review_rows(archive, manifest, args.indexes, args):
            print(json.dumps(row, allow_nan=False))


if __name__ == "__main__":
    main()
