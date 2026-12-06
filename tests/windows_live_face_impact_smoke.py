"""Packaged Windows live-training/diagnostic flow through the synthetic USB adapter."""

import argparse
import io
import json
import os
import socket
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile


def _wait(read, accept, message):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        try:
            value = read()
            if accept(value):
                return value
        except (URLError, TimeoutError):
            pass
        time.sleep(0.06)
    raise RuntimeError(message)


def _requests(origin):
    def get(path):
        with urlopen(origin + path, timeout=5) as response:
            return response.read()

    def post(path, value):
        headers = {"Content-Type": "application/json", "X-OpenFlight-Smoke": "usb-fixture",
                   "X-OpenFlight-Camera-Setup": "1", "X-OpenFlight-Physical-Camera": "synthetic-training-authorization"}
        request = Request(origin + path, data=json.dumps(value).encode(), headers=headers)
        with urlopen(request, timeout=5) as response:
            return json.load(response)
    return get, post


def _check_archive(raw, run):
    with ZipFile(io.BytesIO(raw)) as archive:
        assert archive.testzip() is None
        info = json.loads(archive.read("manifest.json"))
        assert info["run_id"] == run and info["candidate_recordings"] == 2, info
        assert info["saved_shots"] == 2 and info["saved_shot_original_clips"] == 0, info
        rows = [json.loads(line) for line in archive.read("saved-evidence.jsonl").splitlines()]
        assert len(rows) == 2 and all(row["provenance"]["live_run_id"] == run for row in rows)
        assert all(row["evidence"]["measurement_status"] == "withheld" for row in rows)
        assert "shot_id" in archive.read("shots.csv").decode()
        assert not info["sensor_exposure_timing_verified"] and not info["physical_accuracy_validated_by_export"]
        clips = [name for name in archive.namelist() if name.endswith("/recording.json")]
        assert len(clips) == 2
        for name in clips:
            recording = json.loads(archive.read(name))
            candidate = recording["candidate_diagnostic"]
            assert candidate["decision"] == "accepted" and candidate["run_id"] == run
            assert not candidate["physically_validated"]
            first = recording["frames"][0]
            clip_bytes = archive.read(name.removesuffix("recording.json") + first["file"])
            assert sha256(clip_bytes).hexdigest() == first["sha256"]
    return info


def _exercise(origin):
    get, post = _requests(origin)

    def call(action, body=None):
        return post("/api/face-impact/camera-setup/" + action, body or {})

    def live():
        return call("continuous-live-status")["live"]

    def training(action):
        return post("/api/test/usb-training/" + action, {})

    _wait(lambda: get("/api/camera/usb/status"), bool, "Packaged USB fixture never answered")
    assert training("connect")["connected"]
    _wait(lambda: json.loads(get("/api/camera/usb/status")),
          lambda x: x.get("identity", {}).get("opened") == "synthetic-training-camera"
          and x.get("delivered_size"),
          "Packaged training fixture never delivered its native-mode raster")
    current = call("continuous-live-start", {
        "threshold": 220, "minimum_area": 200, "marker_threshold": 100,
        "capture_window": {"pre_frames": 7, "post_frames": 3},
        "diagnostic_limit_mib": 40,
    })["live"]
    run = current["run_id"]
    assert current["retain_candidate_diagnostics"] and not current["retain_original_clips"]
    assert training("play")["playing"]
    after = _wait(live, lambda status: status["confirmed_count"] == 2 and status["candidate_diagnostic_count"] == 2,
                  "Packaged training did not save two distinct shots and candidate clips")
    assert after["supported_impact_count"] == 0 and after["latest_eligible_shot"] is None
    assert after["latest_shot"]["measurement_status"] == "withheld"
    assert after["processing_diagnostics"]["detector"]["samples"] > 0
    assert call("continuous-live-stop")["live"]["state"] == "stopped"
    ticket = call("continuous-live-diagnostic-bundle", {"run_id": run, "include_originals": True, "include_session_results": True})["download"]
    return _check_archive(get(ticket), run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [str(args.fixture.resolve())]
    if args.fixture.suffix == ".py":
        command.insert(0, sys.executable)
    env = {**os.environ, "OPENFLIGHT_USB_TEST_PORT": str(port)}
    with subprocess.Popen(command, env=env, stdout=sys.stderr) as process:
        try:
            print(json.dumps(_exercise(f"http://127.0.0.1:{port}")))
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
