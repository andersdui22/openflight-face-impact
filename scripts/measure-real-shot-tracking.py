"""Compare legacy and iteration-1 tracking on one recording or the synthetic fixture.

Synthetic results are not measurements of real golf shots. A recording result
repeats the same code path and still does not establish physical accuracy.
"""

import argparse
import hashlib
import json
from pathlib import Path

from openflight.camera.offline_marker_tracking import MarkerTracker
from openflight.camera.real_shot_tracking import (
    RealShotTracker,
    marker_points,
    measure_synthetic_sequence,
    track_generation,
)
from openflight.camera.recording_observations import (
    BallContinuity,
    ball_observation,
    decode_recorded_luma,
)


def _recording_frames(path: Path):
    from openflight.camera.continuous_recording import open_recording, read_payload

    manifest = open_recording(path)
    payload_path = path / "frames.bin"

    def frames():
        with payload_path.open("rb") as stream:
            for entry in manifest["frames"]:
                payload = read_payload(stream, entry)
                yield decode_recorded_luma(payload, manifest["mode"])

    return manifest, frames


def summarize_images(images, *, ball_threshold=140, ball_minimum_area=80, marker_threshold=200):
    """Run both trackers in one pass. No ground truth is inferred."""
    legacy_ball = BallContinuity()
    legacy_markers = MarkerTracker()
    candidate = RealShotTracker(
        ball_threshold=ball_threshold,
        ball_minimum_area=ball_minimum_area,
        marker_threshold=marker_threshold,
    )
    legacy_departures = 0
    previous = None
    generations = set()
    for index, image in enumerate(images):
        ball = ball_observation(image, ball_threshold, ball_minimum_area)
        state = legacy_ball.observe(ball, False)
        if state == "ball_departed" and previous != "ball_departed":
            legacy_departures += 1
        previous = state
        points = marker_points(
            image,
            ball,
            mask_radius_margin=2,
            marker_threshold=marker_threshold,
        )
        tracking = legacy_markers.update(points if points is not None else None)
        generation = track_generation(tracking)
        if generation is not None:
            generations.add(generation)
        candidate.observe_image(image, index)
    report = candidate.report()
    return {
        "evidence_class": "unverified_recording",
        "physically_validated": False,
        "legacy_confirmed_departures": legacy_departures,
        "candidate_confirmed_departures": len(report["shots"]),
        "legacy_clubhead_generations": sorted(generations),
        "candidate_clubhead_generations": sorted(
            {
                frame["clubhead_generation"]
                for frame in report["frames"]
                if frame["clubhead_generation"] is not None
            }
        ),
        "shots": [
            {
                "shot_number": shot["shot_number"],
                "contact_frame_estimate": shot["contact_frame_estimate"],
                "coordinate_status": shot["coordinate_status"],
                "face_u": shot["face_u"],
                "face_v": shot["face_v"],
                "x_mm": shot["x_mm"],
                "y_mm": shot["y_mm"],
            }
            for shot in report["shots"]
        ],
    }


def _sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--synthetic", action="store_true")
    source.add_argument("--recording", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ball-threshold", type=int, default=140)
    parser.add_argument("--minimum-area", type=int, default=80)
    parser.add_argument("--marker-threshold", type=int, default=200)
    args = parser.parse_args()
    if args.synthetic:
        _report, metrics = measure_synthetic_sequence()
        payload = {
            "note": "Syntetisk sekvens. Ikke et virkeligt golfslag og ikke fysisk nøjagtighed.",
            **metrics,
        }
    else:
        recording = args.recording
        manifest, frames = _recording_frames(recording)
        payload = summarize_images(
            frames(),
            ball_threshold=args.ball_threshold,
            ball_minimum_area=args.minimum_area,
            marker_threshold=args.marker_threshold,
        )
        payload.update(
            {
                "note": "Uverificeret optagelse. Tider er frameindeks, ikke sensoreksponering.",
                "recording_id": manifest.get("id"),
                "recording_state": manifest.get("state"),
                "frame_count": len(manifest["frames"]),
                "frames_sha256": _sha256(recording / "frames.bin"),
            }
        )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, allow_nan=False, ensure_ascii=False)
    args.out.write_text(text + "\n", encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
