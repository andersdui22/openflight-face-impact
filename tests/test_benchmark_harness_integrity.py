"""Regression coverage for the open Benchmark Harness Integrity gate."""

import importlib.util
import json
import subprocess
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest

from openflight.camera.experimental_face_markers import extract_offline_marker_components
from openflight.camera.marker_tracking_benchmark import score
from openflight.camera.recording_observations import (
    analyze_recording,
    effective_marker_max_area_px,
)


def _load_harness():
    path = Path(__file__).resolve().parents[1] / "scripts" / "check-marker-benchmark-v11.py"
    spec = importlib.util.spec_from_file_location("check_marker_benchmark_v11", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


HARNESS = _load_harness()


def _git(checkout, *args):
    subprocess.run(["git", "-C", str(checkout), *args], check=True, capture_output=True, text=True)


def _commit_repo(checkout):
    checkout.mkdir()
    hooks = checkout / "hooks"
    hooks.mkdir()
    _git(checkout, "init")
    _git(checkout, "config", "user.email", "gate@example.com")
    _git(checkout, "config", "user.name", "Gate Test")
    _git(checkout, "config", "commit.gpgsign", "false")
    _git(checkout, "config", "core.hooksPath", str(hooks))
    (checkout / "tracked.txt").write_text("one\n", encoding="utf-8")
    _git(checkout, "add", "tracked.txt")
    _git(checkout, "commit", "-m", "init")
    return _git_stdout(checkout, "rev-parse", "HEAD")


def _git_stdout(checkout, *args):
    result = subprocess.run(
        ["git", "-C", str(checkout), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _transfer(path, config):
    with ZipFile(path, "w") as archive:
        archive.writestr("frozen_config.json", json.dumps(config, indent=2))
    return sha256(path.read_bytes()).hexdigest()


def _invoke(monkeypatch, checkout, commit, archive, out, config_sha, package_sha):
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    calls = []

    def stop(args, output, root, env):
        calls.append(json.loads((output / "manifest.json").read_text(encoding="utf-8")))
        assert (root / "frozen_config.json").is_file()
        assert env["PYTHONHASHSEED"] == "0"
        assert args.commit == commit
        return 0

    monkeypatch.setattr(HARNESS, "run_benchmark", stop)
    status = HARNESS.main(
        [
            str(archive),
            "--checkout",
            str(checkout),
            "--commit",
            commit,
            "--out",
            str(out),
            "--frozen-config-sha256",
            config_sha,
        ]
    )
    return status, calls


def test_rejects_checkout_whose_head_does_not_match_commit(tmp_path):
    checkout = tmp_path / "checkout"
    head = _commit_repo(checkout)
    with pytest.raises(HARNESS.HarnessIntegrityError, match="does not match"):
        HARNESS.verify_git_head(checkout, "0" * 40)
    assert HARNESS.verify_git_head(checkout, head) == head


def test_rejects_checkout_when_git_head_cannot_be_resolved(tmp_path):
    checkout = tmp_path / "not-a-repo"
    checkout.mkdir()
    with pytest.raises(HARNESS.HarnessIntegrityError, match="cannot be resolved"):
        HARNESS.verify_git_head(checkout, "a" * 40)
    with pytest.raises(SystemExit) as caught:
        HARNESS.main(
            [
                "missing.zip",
                "--checkout",
                str(checkout),
                "--commit",
                "a" * 40,
                "--out",
                str(tmp_path / "out"),
                "--frozen-config-sha256",
                "b" * 64,
            ]
        )
    assert caught.value.code == 2


@pytest.mark.parametrize("mutation", ("modified", "staged", "untracked"))
def test_rejects_dirty_worktree(tmp_path, mutation):
    checkout = tmp_path / "checkout"
    head = _commit_repo(checkout)
    if mutation == "modified":
        (checkout / "tracked.txt").write_text("two\n", encoding="utf-8")
    elif mutation == "staged":
        (checkout / "tracked.txt").write_text("two\n", encoding="utf-8")
        _git(checkout, "add", "tracked.txt")
    else:
        (checkout / "extra.txt").write_text("new\n", encoding="utf-8")
    assert _git_stdout(checkout, "status", "--porcelain")
    with pytest.raises(HARNESS.HarnessIntegrityError, match="dirty working tree"):
        HARNESS.verify_clean_worktree(checkout)
    with pytest.raises(SystemExit) as caught:
        HARNESS.main(
            [
                "missing.zip",
                "--checkout",
                str(checkout),
                "--commit",
                head,
                "--out",
                str(tmp_path / "out"),
                "--frozen-config-sha256",
                "b" * 64,
            ]
        )
    assert caught.value.code == 2


def test_package_sha256_accepts_matching_digest_and_rejects_mismatch(tmp_path):
    archive = tmp_path / "package.bin"
    archive.write_bytes(b"benchmark-package")
    digest = sha256(b"benchmark-package").hexdigest()
    assert HARNESS.verify_package_sha256(archive, digest) == digest
    assert HARNESS.verify_package_sha256(archive, digest.upper()) == digest
    with pytest.raises(HARNESS.HarnessIntegrityError, match="package SHA-256 mismatch"):
        HARNESS.verify_package_sha256(archive, "0" * 64)
    with pytest.raises(HARNESS.HarnessIntegrityError, match="cannot be read"):
        HARNESS.verify_package_sha256(tmp_path / "absent.bin", digest)


def test_frozen_config_hash_accepts_canonical_form_and_rejects_mismatch():
    pretty = '{\n  "b": 1,\n  "a": {"d": 2, "c": 3}\n}\n'
    config = json.loads(pretty)
    digest = HARNESS.canonical_config_sha256(config)
    reordered = {"a": {"c": 3, "d": 2}, "b": 1}
    assert HARNESS.canonical_config_sha256(reordered) == digest
    assert HARNESS.verify_frozen_config_sha256(reordered, digest.upper()) == digest
    with pytest.raises(
        HARNESS.HarnessIntegrityError, match="frozen configuration SHA-256 mismatch"
    ):
        HARNESS.verify_frozen_config_sha256({"a": {"c": 3, "d": 9}, "b": 1}, digest)
    with pytest.raises(HARNESS.HarnessIntegrityError, match="JSON object"):
        HARNESS.canonical_config_sha256([config])


def test_runner_records_verified_digests_before_replay(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    head = _commit_repo(checkout)
    config = {"threshold": 100, "marker_max_area": 400, "split": "A"}
    archive = tmp_path / "transfer.zip"
    package_sha = _transfer(archive, config)
    config_sha = HARNESS.canonical_config_sha256(config)
    out = tmp_path / "out"
    status, calls = _invoke(monkeypatch, checkout, head, archive, out, config_sha, package_sha)
    assert status == 0
    assert calls == [
        {
            "commit": head,
            "frozen_config_sha256": config_sha,
            "package_sha256": package_sha,
            "worktree": "clean",
        }
    ]
    assert json.loads((out / "manifest.json").read_text(encoding="utf-8")) == calls[0]


def test_runner_rejects_package_or_frozen_config_before_replay(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    head = _commit_repo(checkout)
    config = {"threshold": 100}
    archive = tmp_path / "transfer.zip"
    package_sha = _transfer(archive, config)
    config_sha = HARNESS.canonical_config_sha256(config)
    monkeypatch.setattr(HARNESS, "run_benchmark", lambda *args: pytest.fail("benchmark ran"))

    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", "0" * 64)
    with pytest.raises(SystemExit) as mismatch:
        HARNESS.main(
            [
                str(archive),
                "--checkout",
                str(checkout),
                "--commit",
                head,
                "--out",
                str(tmp_path / "sha-out"),
                "--frozen-config-sha256",
                config_sha,
            ]
        )
    assert mismatch.value.code == 2
    assert not (tmp_path / "sha-out").exists()

    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    with pytest.raises(SystemExit) as frozen:
        HARNESS.main(
            [
                str(archive),
                "--checkout",
                str(checkout),
                "--commit",
                head,
                "--out",
                str(tmp_path / "config-out"),
                "--frozen-config-sha256",
                "f" * 64,
            ]
        )
    assert frozen.value.code == 2
    assert not (tmp_path / "config-out" / "manifest.json").exists()


def _frame(blocks):
    raster = np.zeros((120, 160), np.uint8)
    for x, y, width, height in blocks:
        raster[y : y + height, x : x + width] = 255
    payload = raster.tobytes()
    stream = BytesIO(payload)
    manifest = {
        "id": "fixture",
        "state": "complete",
        "app_sha": "synthetic",
        "mode": {"width": 160, "height": 120, "pixel_format": "GRAY8"},
        "frames": [
            {
                "index": 0,
                "offset": 0,
                "size": len(payload),
                "sha256": sha256(payload).hexdigest(),
                "host_timestamp_ns": 0,
                "driver_sample": {"delivery_sequence": 1},
            }
        ],
        "result": {},
    }
    return raster, stream, manifest


def test_metadata_reports_effective_max_area_without_changing_extraction():
    assert effective_marker_max_area_px(400, 200) == 199
    assert effective_marker_max_area_px(400, 25) == 32
    assert effective_marker_max_area_px(18, 200) == 18
    cases = (
        (200, 400, ((20, 20, 14, 14), (20, 60, 30, 10)), 199, [196]),
        (25, 50, ((20, 20, 4, 4), (40, 40, 6, 6)), 32, [16]),
        (200, 18, ((20, 20, 4, 4), (40, 40, 5, 5)), 18, [16]),
    )
    for minimum_area, requested, blocks, cap, kept_areas in cases:
        raster, stream, manifest = _frame(blocks)
        report = analyze_recording(
            stream,
            manifest,
            100,
            minimum_area,
            4,
            marker_max_area=requested,
        )
        areas = [shape["area_px2"] for shape in report["frames"][0]["marker_shapes"]]
        assert report["marker_tracking"]["max_area_px"] == cap
        assert report["marker_tracking"]["max_area_px"] == effective_marker_max_area_px(
            requested,
            minimum_area,
        )
        assert areas == kept_areas
        assert report["frames"][0]["ball"] is None
        effective = [
            shape.area_px2
            for shape in extract_offline_marker_components(
                raster,
                threshold=100,
                min_area_px=5,
                max_area_px=cap,
            )
        ]
        requested_areas = [
            shape.area_px2
            for shape in extract_offline_marker_components(
                raster,
                threshold=100,
                min_area_px=5,
                max_area_px=requested,
            )
        ]
        assert areas == effective
        if requested == cap:
            assert requested_areas == effective
        else:
            assert requested_areas != effective


def test_documents_known_defect_identity_scoring_uses_3px_regardless_of_tolerance():
    """Document the known internal-scorer defect under this gate.

    ``marker_tracking_benchmark.score`` reports centroid totals at 1, 2, and 3 px,
    then scores identity on the 3 px association regardless of those tighter
    tolerances. The counts below are the defect. This gate does not fix the scorer.
    """

    def report(distance):
        expected = [
            {"position_px": [0.0, 0.0], "verified_id": "P1"},
            {"position_px": [10.0, 0.0], "verified_id": "P2"},
        ]
        observed = [
            {"id": "P1", "observed": True, "position_px": [distance, 0.0]},
            {"id": "P2", "observed": True, "position_px": [10.0, 0.0]},
        ]
        return score(
            {
                "recording_id": "fixture",
                "schema_version": 1,
                "evidence_class": "synthetic",
                "frames": [{"index": 0, "markers": expected}],
            },
            {
                "recording_id": "fixture",
                "frames": [{"index": 0, "marker_tracking": {"tracks": observed}}],
            },
        )

    within_three = report(2.5)
    assert within_three["centroid_tolerances_px"]["1"]["true_positive"] == 1
    assert within_three["centroid_tolerances_px"]["2"]["true_positive"] == 1
    assert within_three["centroid_tolerances_px"]["3"]["true_positive"] == 2
    assert within_three["verified_identity_matches"] == 2
    assert within_three["verified_identity_comparisons"] == 2
    beyond_three = report(3.5)
    assert beyond_three["centroid_tolerances_px"]["3"]["true_positive"] == 1
    assert beyond_three["verified_identity_matches"] == 1
    assert beyond_three["verified_identity_comparisons"] == 1
