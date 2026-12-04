"""Regression coverage for the open Benchmark Harness Integrity gate."""

import importlib.util
import json
import os
import stat
import subprocess
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo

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
    _snapshot_package(checkout)
    _git(checkout, "add", "tracked.txt", "src")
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
        archive.writestr("tools/PR63_Config.json", json.dumps(config, indent=2))
    return sha256(path.read_bytes()).hexdigest()


def _invoke(monkeypatch, checkout, commit, archive, out, config_sha, package_sha):
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    calls = []

    def stop(args, output, root, env):
        calls.append(json.loads((output / "manifest.json").read_text(encoding="utf-8")))
        assert (root / "tools" / "PR63_Config.json").is_file()
        assert env["PYTHONDONTWRITEBYTECODE"] == "1"
        assert env["PYTHONNOUSERSITE"] == "1"
        assert "PYTHONPATH" not in env
        assert "GIT_DIR" not in env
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
    raw = json.dumps(config, indent=2)
    package_sha = _transfer(archive, config)
    config_sha = HARNESS.canonical_config_sha256(config)
    out = tmp_path / "out"
    status, calls = _invoke(monkeypatch, checkout, head, archive, out, config_sha, package_sha)
    assert status == 0
    manifest = calls[0]
    assert manifest["commit"] == head
    assert manifest["verified_commit"] == head
    assert len(manifest["verified_tree_sha"]) == 40
    assert manifest["frozen_config_path"] == "tools/PR63_Config.json"
    assert manifest["frozen_config_raw_sha256"] == sha256(raw.encode()).hexdigest()
    assert manifest["frozen_config_sha256"] == config_sha
    assert manifest["package_sha256"] == package_sha
    assert manifest["worktree"] == "clean"
    assert manifest["isolated_source_root"] == "verified_src"
    assert manifest["source_snapshot_mode"] == "git-tree-blobs"
    assert manifest["snapshot_symlink_count"] == 0
    assert len(manifest["snapshot_manifest_sha256"]) == 64
    assert manifest["isolated_cwd"] == "replay_cwd"
    assert manifest["verified_openflight_file"].endswith("verified_src/src/openflight/__init__.py")
    assert manifest["python_executable"]
    assert json.loads((out / "manifest.json").read_text(encoding="utf-8")) == manifest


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


def _zip(path, files):
    with ZipFile(path, "w") as archive:
        for name, content in files.items():
            data = content.encode("utf-8") if isinstance(content, str) else content
            archive.writestr(name, data)
    return sha256(path.read_bytes()).hexdigest()


def _block_replay(monkeypatch):
    monkeypatch.setattr(
        HARNESS, "run_benchmark", lambda *args, **kwargs: pytest.fail("benchmark ran")
    )


def _main(checkout, archive, out, config_sha):
    return HARNESS.main(
        [
            str(archive),
            "--checkout",
            str(checkout),
            "--commit",
            _git_stdout(checkout, "rev-parse", "HEAD"),
            "--out",
            str(out),
            "--frozen-config-sha256",
            config_sha,
        ]
    )


def test_accepts_original_pr63_config_and_records_identity(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    config = {"threshold": 100, "marker_max_area": 400}
    raw = json.dumps(config, indent=2)
    archive = tmp_path / "transfer.zip"
    package_sha = _zip(archive, {"tools/PR63_Config.json": raw})
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    seen = {}

    def stop(args, output, root, env):
        del args, env
        seen["manifest"] = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        assert (root / "tools" / "PR63_Config.json").read_text(encoding="utf-8") == raw
        return 0

    monkeypatch.setattr(HARNESS, "run_benchmark", stop)
    assert _main(checkout, archive, tmp_path / "out", HARNESS.canonical_config_sha256(config)) == 0
    assert seen["manifest"]["frozen_config_path"] == "tools/PR63_Config.json"
    assert seen["manifest"]["frozen_config_sha256"] == HARNESS.canonical_config_sha256(config)
    assert seen["manifest"]["frozen_config_raw_sha256"] == sha256(raw.encode()).hexdigest()


def test_rejects_missing_pr63_config_even_when_root_frozen_config_matches(
    tmp_path, monkeypatch, capsys
):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    config = {"threshold": 100}
    archive = tmp_path / "transfer.zip"
    package_sha = _zip(archive, {"frozen_config.json": json.dumps(config)})
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    _block_replay(monkeypatch)
    with pytest.raises(SystemExit) as caught:
        _main(checkout, archive, tmp_path / "out", HARNESS.canonical_config_sha256(config))
    assert caught.value.code == 2
    assert "ambiguous" in capsys.readouterr().err


def test_rejects_tampered_pr63_config_hash(tmp_path, monkeypatch, capsys):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    archive = tmp_path / "transfer.zip"
    package_sha = _zip(archive, {"tools/PR63_Config.json": '{"threshold": 5}'})
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    _block_replay(monkeypatch)
    trusted = HARNESS.canonical_config_sha256({"threshold": 100})
    with pytest.raises(SystemExit) as caught:
        _main(checkout, archive, tmp_path / "out", trusted)
    assert caught.value.code == 2
    assert "SHA-256 mismatch" in capsys.readouterr().err


def test_rejects_ambiguous_root_frozen_config_beside_pr63(tmp_path, monkeypatch, capsys):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    trusted = {"threshold": 100, "marker_max_area": 400}
    archive = tmp_path / "transfer.zip"
    package_sha = _zip(
        archive,
        {
            "frozen_config.json": json.dumps(trusted),
            "tools/PR63_Config.json": json.dumps({"threshold": 1, "marker_max_area": 9}),
        },
    )
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    _block_replay(monkeypatch)
    with pytest.raises(SystemExit) as caught:
        _main(checkout, archive, tmp_path / "out", HARNESS.canonical_config_sha256(trusted))
    assert caught.value.code == 2
    assert "ambiguous" in capsys.readouterr().err


def test_rejects_duplicate_pr63_config_anywhere_else(tmp_path, monkeypatch, capsys):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    config = {"threshold": 100}
    archive = tmp_path / "transfer.zip"
    package_sha = _zip(
        archive,
        {
            "tools/PR63_Config.json": json.dumps(config),
            "nested/PR63_Config.json": json.dumps(config),
        },
    )
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    _block_replay(monkeypatch)
    with pytest.raises(SystemExit) as caught:
        _main(checkout, archive, tmp_path / "out", HARNESS.canonical_config_sha256(config))
    assert caught.value.code == 2
    assert "PR63" in capsys.readouterr().err


def test_rejects_pr63_symlink_and_invalid_config_documents(tmp_path):
    root = tmp_path / "root"
    tools = root / "tools"
    tools.mkdir(parents=True)
    outside = tmp_path / "outside.json"
    outside.write_text('{"threshold": 1}\n', encoding="utf-8")
    (tools / "PR63_Config.json").symlink_to(outside)
    with pytest.raises(HARNESS.HarnessIntegrityError, match="regular file|symlink"):
        HARNESS.verify_pr63_config(root, HARNESS.canonical_config_sha256({"threshold": 1}))
    (tools / "PR63_Config.json").unlink()
    (tools / "PR63_Config.json").write_text("{", encoding="utf-8")
    with pytest.raises(HARNESS.HarnessIntegrityError, match="cannot be read"):
        HARNESS.verify_pr63_config(root, "a" * 64)
    (tools / "PR63_Config.json").write_text("[1]", encoding="utf-8")
    with pytest.raises(HARNESS.HarnessIntegrityError, match="JSON object"):
        HARNESS.verify_pr63_config(root, "b" * 64)


def test_rejects_archive_member_that_escapes_or_is_a_symlink(tmp_path):
    escaped = tmp_path / "escape.zip"
    with ZipFile(escaped, "w") as archive:
        archive.writestr("../escaped.txt", "nope")
        archive.writestr("tools/PR63_Config.json", '{"a": 1}')
    root = tmp_path / "root"
    root.mkdir()
    with pytest.raises(HARNESS.HarnessIntegrityError, match="escapes"):
        HARNESS.extract_archive(escaped, root)
    assert not (tmp_path / "escaped.txt").exists()
    linked = tmp_path / "link.zip"
    info = ZipInfo("tools/PR63_Config.json")
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with ZipFile(linked, "w") as archive:
        archive.writestr(info, "../outside.json")
    with pytest.raises(HARNESS.HarnessIntegrityError, match="symlink"):
        HARNESS.extract_archive(linked, root)


def _run_replay_shim(tools, config_text, canonical, raw_sha):
    del config_text
    snapshot = tools.parent / "verified_src"
    if not (snapshot / "src" / "openflight" / "__init__.py").is_file():
        _snapshot_package(snapshot)
    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            HARNESS.REPLAY,
            str(tools),
            "c" * 40,
            str(tools.parent),
            str(tools.parent),
            str(tools.parent / "out"),
            "A",
            canonical,
            raw_sha,
            str(snapshot),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_replay_shim_binds_exact_pr63_config_before_run(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    config = {"threshold": 100}
    raw = json.dumps(config, indent=2)
    (tools / "PR63_Config.json").write_text(raw, encoding="utf-8")
    canonical = HARNESS.canonical_config_sha256(config)
    raw_sha = sha256(raw.encode()).hexdigest()
    (tools / "replay_pr63_transfer.py").write_text(
        "from pathlib import Path\n"
        "CONFIG_PATH = Path(__file__).resolve().parent / 'decoy.json'\n"
        "def run(args):\n"
        "    raise SystemExit('replay ran')\n",
        encoding="utf-8",
    )
    mismatched = _run_replay_shim(tools, raw, canonical, raw_sha)
    combined = mismatched.stdout + mismatched.stderr
    assert mismatched.returncode != 0
    assert "replay config path mismatch" in combined
    assert "replay ran" not in combined
    (tools / "replay_pr63_transfer.py").write_text(
        "from pathlib import Path\n"
        "CONFIG_PATH = Path(__file__).resolve().parent / 'PR63_Config.json'\n"
        "def run(args):\n"
        "    Path(args.out).mkdir(parents=True)\n"
        "    (Path(args.out) / 'ran').write_text('yes', encoding='utf-8')\n",
        encoding="utf-8",
    )
    (tools / "PR63_Config.json").write_text('{"threshold": 1}', encoding="utf-8")
    tampered = _run_replay_shim(tools, raw, canonical, raw_sha)
    assert tampered.returncode != 0
    assert "SHA-256" in (tampered.stdout + tampered.stderr)
    assert not (tools.parent / "out" / "ran").exists()
    (tools / "PR63_Config.json").write_text(raw, encoding="utf-8")
    matched = _run_replay_shim(tools, raw, canonical, raw_sha)
    assert matched.returncode == 0
    assert (tools.parent / "out" / "ran").read_text(encoding="utf-8") == "yes"


@pytest.mark.parametrize("mutation", ("modified", "staged", "untracked"))
def test_rejects_ordinary_dirty_states_under_strict_status(tmp_path, mutation):
    checkout = tmp_path / "strict"
    _commit_repo(checkout)
    _git(checkout, "config", "status.showUntrackedFiles", "no")
    if mutation == "modified":
        (checkout / "tracked.txt").write_text("two\n", encoding="utf-8")
    elif mutation == "staged":
        (checkout / "tracked.txt").write_text("two\n", encoding="utf-8")
        _git(checkout, "add", "tracked.txt")
    else:
        (checkout / "extra.txt").write_text("new\n", encoding="utf-8")
    with pytest.raises(HARNESS.HarnessIntegrityError, match="dirty working tree"):
        HARNESS.verify_clean_worktree(checkout)


def test_rejects_untracked_hidden_by_repo_show_untracked_files(tmp_path):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    _git(checkout, "config", "status.showUntrackedFiles", "no")
    (checkout / "hidden.txt").write_text("x\n", encoding="utf-8")
    with pytest.raises(HARNESS.HarnessIntegrityError, match="dirty working tree"):
        HARNESS.verify_clean_worktree(checkout)


def test_rejects_untracked_hidden_by_git_config_global_excludes(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    (checkout / "hidden.txt").write_text("x\n", encoding="utf-8")
    exclude = tmp_path / "exclude"
    exclude.write_text("hidden.txt\n", encoding="utf-8")
    global_config = tmp_path / "global.gitconfig"
    global_config.write_text(
        f"[status]\n\tshowUntrackedFiles = no\n[core]\n\texcludesFile = {exclude}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(global_config))
    with pytest.raises(HARNESS.HarnessIntegrityError, match="dirty working tree"):
        HARNESS.verify_clean_worktree(checkout)


def test_rejects_untracked_hidden_by_git_config_count(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    (checkout / "hidden.txt").write_text("x\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "status.showUntrackedFiles")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "no")
    with pytest.raises(HARNESS.HarnessIntegrityError, match="dirty working tree"):
        HARNESS.verify_clean_worktree(checkout)


def test_rejects_untracked_hidden_by_git_config_parameters(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    (checkout / "hidden.txt").write_text("x\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "'status.showUntrackedFiles=no'")
    with pytest.raises(HARNESS.HarnessIntegrityError, match="dirty working tree"):
        HARNESS.verify_clean_worktree(checkout)


def test_rejects_dirty_checkout_when_git_env_points_at_clean_decoy(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    (checkout / "tracked.txt").write_text("two\n", encoding="utf-8")
    decoy = tmp_path / "decoy"
    _commit_repo(decoy)
    monkeypatch.setenv("GIT_DIR", str(decoy / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(decoy))
    monkeypatch.setenv("GIT_INDEX_FILE", str(decoy / ".git" / "index"))
    with pytest.raises(HARNESS.HarnessIntegrityError, match="dirty working tree"):
        HARNESS.verify_clean_worktree(checkout)


def test_rejects_checkout_that_is_not_the_worktree_root(tmp_path):
    checkout = tmp_path / "checkout"
    head = _commit_repo(checkout)
    nested = checkout / "nested"
    nested.mkdir()
    with pytest.raises(HARNESS.HarnessIntegrityError, match="worktree root"):
        HARNESS.verify_git_head(nested, head)
    with pytest.raises(HARNESS.HarnessIntegrityError, match="worktree root"):
        HARNESS.verify_clean_worktree(nested)


def test_clean_check_fails_closed_when_git_cannot_run(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)

    def boom(*args, **kwargs):
        raise OSError("git missing")

    monkeypatch.setattr(HARNESS.subprocess, "run", boom)
    with pytest.raises(HARNESS.HarnessIntegrityError):
        HARNESS.verify_clean_worktree(checkout)


def test_documents_gitignore_and_info_exclude_remain_invisible(tmp_path):
    """Document the remaining untracked-file blind spot for this gate.

    ``git status --untracked-files=all`` still omits paths matched by a tracked
    ``.gitignore`` or by ``.git/info/exclude``. A clean result does not prove
    those paths are absent, and paths outside ``--checkout`` are not inspected.
    """
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    (checkout / ".gitignore").write_text("secret.txt\n", encoding="utf-8")
    _git(checkout, "add", ".gitignore")
    _git(checkout, "commit", "-m", "ignore secret")
    (checkout / "secret.txt").write_text("hidden by gitignore\n", encoding="utf-8")
    exclude = checkout / ".git" / "info" / "exclude"
    exclude.write_text(exclude.read_text(encoding="utf-8") + "local-only.txt\n", encoding="utf-8")
    (checkout / "local-only.txt").write_text("hidden by info exclude\n", encoding="utf-8")
    HARNESS.verify_clean_worktree(checkout)


def _hide_tracked_edit(checkout, flag):
    (checkout / "tracked.txt").write_text("hidden edit\n", encoding="utf-8")
    _git(checkout, "update-index", flag, "tracked.txt")


def test_rejects_assume_unchanged_tracked_edit(tmp_path):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    _hide_tracked_edit(checkout, "--assume-unchanged")
    with pytest.raises(HARNESS.HarnessIntegrityError, match="index"):
        HARNESS.verify_clean_worktree(checkout)


def test_rejects_skip_worktree_tracked_edit(tmp_path):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    _hide_tracked_edit(checkout, "--skip-worktree")
    with pytest.raises(HARNESS.HarnessIntegrityError, match="index"):
        HARNESS.verify_clean_worktree(checkout)


def test_rejects_symlink_checkout_path(tmp_path):
    checkout = tmp_path / "checkout"
    head = _commit_repo(checkout)
    link = tmp_path / "via-link"
    link.symlink_to(checkout, target_is_directory=True)
    with pytest.raises(HARNESS.HarnessIntegrityError, match="symlink"):
        HARNESS.verify_git_head(link, head)


def test_rejects_duplicate_archive_member_names(tmp_path):
    archive = tmp_path / "duplicate.zip"
    with ZipFile(archive, "w") as bundle:
        bundle.writestr("tools/PR63_Config.json", '{"threshold": 1}')
        bundle.writestr("tools/PR63_Config.json", '{"threshold": 2}')
    root = tmp_path / "extracted"
    root.mkdir()
    with pytest.raises(HARNESS.HarnessIntegrityError, match="duplicate"):
        HARNESS.extract_archive(archive, root)


def test_swapped_transfer_path_is_not_extracted(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    _commit_repo(checkout)
    good = '{"threshold": 100}'
    archive = tmp_path / "transfer.zip"
    package_sha = _zip(archive, {"tools/PR63_Config.json": good})
    bad = tmp_path / "bad.zip"
    _zip(bad, {"tools/PR63_Config.json": '{"threshold": 9}'})
    bad_bytes = bad.read_bytes()
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    real_zip = HARNESS.ZipFile

    def wrapped(file, mode="r", *args, **kwargs):
        if not hasattr(file, "read"):
            Path(file).write_bytes(bad_bytes)
        return real_zip(file, mode, *args, **kwargs)

    monkeypatch.setattr(HARNESS, "ZipFile", wrapped)
    seen = {}

    def stop(args, output, root, env):
        del args, output, env
        seen["config"] = (root / "tools" / "PR63_Config.json").read_text(encoding="utf-8")
        return 0

    monkeypatch.setattr(HARNESS, "run_benchmark", stop)
    status = _main(
        checkout, archive, tmp_path / "out", HARNESS.canonical_config_sha256({"threshold": 100})
    )
    assert status == 0
    assert seen["config"] == good


def _snapshot_package(root):
    package = root / "src" / "openflight"
    camera = package / "camera"
    camera.mkdir(parents=True)
    (package / "__init__.py").write_text('MARKER = "verified"\n', encoding="utf-8")
    (camera / "__init__.py").write_text("", encoding="utf-8")
    (camera / "recording_observations.py").write_text('MARKER = "verified"\n', encoding="utf-8")


def test_pythonpath_cwd_and_checkout_cannot_shadow_verified_openflight(tmp_path):
    snapshot = tmp_path / "verified_src"
    _snapshot_package(snapshot)
    fake = tmp_path / "fake"
    _snapshot_package(fake)
    (fake / "src" / "openflight" / "__init__.py").write_text(
        'MARKER = "shadow"\n', encoding="utf-8"
    )
    cwd = tmp_path / "caller"
    cwd.mkdir()
    (cwd / "openflight.py").write_text('MARKER = "cwd"\n', encoding="utf-8")
    checkout = tmp_path / "checkout"
    _snapshot_package(checkout)
    (checkout / "src" / "openflight" / "__init__.py").write_text(
        'MARKER = "worktree"\n', encoding="utf-8"
    )
    tools = tmp_path / "tools"
    tools.mkdir()
    raw = '{"threshold": 1}'
    (tools / "PR63_Config.json").write_text(raw, encoding="utf-8")
    (tools / "replay_pr63_transfer.py").write_text(
        "import json\n"
        "from pathlib import Path\n"
        "CONFIG_PATH = Path(__file__).resolve().parent / 'PR63_Config.json'\n"
        "PR63_CONFIG = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))\n"
        "def run(args):\n"
        "    import openflight\n"
        "    Path(args.out).mkdir(parents=True, exist_ok=True)\n"
        "    (Path(args.out) / 'origin').write_text(openflight.__file__, encoding='utf-8')\n"
        "    (Path(args.out) / 'marker').write_text(openflight.MARKER, encoding='utf-8')\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(fake / "src")
    env["GIT_DIR"] = str(tmp_path / "not-a-git")
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            HARNESS.REPLAY,
            str(tools),
            "c" * 40,
            str(checkout),
            str(tmp_path),
            str(out),
            "A",
            HARNESS.canonical_config_sha256({"threshold": 1}),
            sha256(raw.encode()).hexdigest(),
            str(snapshot),
        ],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    origin = (out / "origin").read_text(encoding="utf-8")
    assert origin.startswith(str((snapshot / "src" / "openflight").resolve()))
    assert (out / "marker").read_text(encoding="utf-8") == "verified"


def _repo_with(path, writer):
    path.mkdir()
    _git(path, "init")
    _git(path, "config", "user.email", "gate@example.com")
    _git(path, "config", "user.name", "Gate Test")
    _git(path, "config", "commit.gpgsign", "false")
    writer(path)
    _git(path, "add", "-A")
    _git(path, "commit", "-m", "init")
    return _git_stdout(path, "rev-parse", "HEAD")


def test_real_repository_commit_symlinks_materialize(tmp_path):
    root = Path(__file__).resolve().parents[1]
    head = _git_stdout(root, "rev-parse", "HEAD")
    dest = tmp_path / "snap"
    info = HARNESS.export_verified_source(root, head, dest)
    link = dest / ".claude" / "skills" / "changelog-generator"
    assert link.is_symlink()
    assert os.readlink(link) == "../../.agents/skills/changelog-generator"
    assert info["snapshot_symlink_count"] >= 16
    assert (dest / ".agents" / "skills" / "changelog-generator" / "SKILL.md").is_file()


def test_rejects_absolute_and_escaping_and_src_symlinks(tmp_path):
    def absolute(path):
        (path / "keep.txt").write_text("ok\n", encoding="utf-8")
        (path / "abs").symlink_to("/tmp/outside")

    repo = tmp_path / "absolute"
    head = _repo_with(repo, absolute)
    with pytest.raises(HARNESS.HarnessIntegrityError, match="absolute"):
        HARNESS.export_verified_source(repo, head, tmp_path / "absolute-snap")

    def escaping(path):
        (path / "keep.txt").write_text("ok\n", encoding="utf-8")
        (path / "out").symlink_to("../../../../../../tmp/outside")

    repo = tmp_path / "escape"
    head = _repo_with(repo, escaping)
    with pytest.raises(HARNESS.HarnessIntegrityError, match="escapes"):
        HARNESS.export_verified_source(repo, head, tmp_path / "escape-snap")

    def import_path(path):
        package = path / "src" / "openflight"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (path / "outside.py").write_text("MARKER = 'x'\n", encoding="utf-8")
        (package / "alias.py").symlink_to("../../outside.py")

    repo = tmp_path / "src-link"
    head = _repo_with(repo, import_path)
    with pytest.raises(HARNESS.HarnessIntegrityError, match="import path"):
        HARNESS.export_verified_source(repo, head, tmp_path / "src-snap")


def test_snapshot_ignores_export_attributes_and_replace_refs(tmp_path):
    def files(path):
        (path / ".gitattributes").write_text(
            "note.txt export-subst\nsecret.txt export-ignore\n", encoding="utf-8"
        )
        (path / "note.txt").write_text("id=$Format:%H$\n", encoding="utf-8")
        (path / "secret.txt").write_text("keep\n", encoding="utf-8")

    repo = tmp_path / "attrs"
    head = _repo_with(repo, files)
    blob = _git_stdout(repo, "rev-parse", "HEAD:secret.txt")
    replaced = subprocess.run(
        ["git", "-C", str(repo), "hash-object", "-w", "--stdin"],
        input=b"replaced\n",
        check=True,
        capture_output=True,
    ).stdout.decode().strip()
    _git(repo, "replace", blob, replaced)
    info_dir = repo / ".git" / "info"
    info_dir.mkdir(exist_ok=True)
    (info_dir / "attributes").write_text("secret.txt export-ignore\n", encoding="utf-8")
    _git(repo, "config", "core.autocrlf", "true")
    dest = tmp_path / "attrs-snap"
    HARNESS.export_verified_source(repo, head, dest)
    assert (dest / "secret.txt").read_bytes() == b"keep\n"
    assert b"$Format:%H$" in (dest / "note.txt").read_bytes()


def test_positive_in_tree_relative_symlink(tmp_path):
    def files(path):
        (path / "docs").mkdir()
        (path / "docs" / "readme.txt").write_text("hello\n", encoding="utf-8")
        (path / "link-readme").symlink_to("docs/readme.txt")

    repo = tmp_path / "links"
    head = _repo_with(repo, files)
    dest = tmp_path / "links-snap"
    info = HARNESS.export_verified_source(repo, head, dest)
    assert os.readlink(dest / "link-readme") == "docs/readme.txt"
    assert info["snapshot_symlink_count"] == 1
    assert (dest / "link-readme").resolve() == (dest / "docs" / "readme.txt").resolve()


def test_rejects_dangling_symlink_under_src(tmp_path):
    """A dangling link under src can be imported. Links outside src may dangle.

    ``.claude/skills/react-best-practices`` points at
    ``.agents/skills/react-best-practices``, which is not in the commit.
    Replay never imports that path, so the snapshot keeps the committed link.
    """

    def files(path):
        package = path / "src" / "openflight"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "missing.py").symlink_to("gone.py")

    repo = tmp_path / "dangling-src"
    head = _repo_with(repo, files)
    with pytest.raises(HARNESS.HarnessIntegrityError, match="not in the commit"):
        HARNESS.export_verified_source(repo, head, tmp_path / "dangling-snap")


def test_replay_adapter_config_dict_runs_real_analyzer_from_snapshot(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    head = _git_stdout(repo, "rev-parse", "HEAD")
    snapshot = tmp_path / "verified_src"
    HARNESS.export_verified_source(repo, head, snapshot)
    tools = tmp_path / "tools"
    tools.mkdir()
    config = {"threshold": 100, "minimum_area": 200, "marker_count": 4}
    raw = json.dumps(config)
    (tools / "PR63_Config.json").write_text(raw, encoding="utf-8")
    (tools / "replay_pr63_transfer.py").write_text(
        "import json\n"
        "from pathlib import Path\n"
        "CONFIG_PATH = Path(__file__).resolve().parent / 'PR63_Config.json'\n"
        "PR63_CONFIG = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))\n"
        "def run(args):\n"
        "    from openflight.camera.recording_observations import analyze_recording\n"
        "    from hashlib import sha256\n"
        "    from io import BytesIO\n"
        "    import numpy as np\n"
        "    raster = np.zeros((32, 32), np.uint8)\n"
        "    payload = raster.tobytes()\n"
        "    stream = BytesIO(payload)\n"
        "    manifest = {'id': 'synthetic-benchmark', 'state': 'complete', 'app_sha': 'synthetic',\n"
        "                'mode': {'width': 32, 'height': 32, 'pixel_format': 'GRAY8'},\n"
        "                'frames': [{'index': 0, 'offset': 0, 'size': len(payload),\n"
        "                            'sha256': sha256(payload).hexdigest(), 'host_timestamp_ns': 0,\n"
        "                            'driver_sample': {'delivery_sequence': 1}}], 'result': {}}\n"
        "    report = analyze_recording(stream, manifest, int(PR63_CONFIG['threshold']),\n"
        "                              int(PR63_CONFIG['minimum_area']), int(PR63_CONFIG['marker_count']))\n"
        "    out = Path(args.out)\n"
        "    out.mkdir(parents=True, exist_ok=True)\n"
        "    (out / 'origin').write_text(analyze_recording.__code__.co_filename, encoding='utf-8')\n"
        "    (out / 'recording').write_text(report['recording_id'], encoding='utf-8')\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    env = HARNESS.replay_environment()
    result = subprocess.run(
        [
            sys.executable, "-I", "-c", HARNESS.REPLAY,
            str(tools), head, str(repo), str(tmp_path), str(out), "A",
            HARNESS.canonical_config_sha256(config), sha256(raw.encode()).hexdigest(),
            str(snapshot),
        ],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    (tmp_path / "cwd").mkdir(exist_ok=True)
    assert result.returncode == 0, result.stderr
    origin = (out / "origin").read_text(encoding="utf-8")
    assert origin.startswith(str(snapshot / "src" / "openflight"))
    assert (out / "recording").read_text(encoding="utf-8") == "synthetic-benchmark"


REPLAY_TOOL = """
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np

CONFIG_PATH = Path(__file__).resolve().parent / "PR63_Config.json"
PR63_CONFIG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

from openflight.camera.recording_observations import analyze_recording


def run(args):
    config = json.loads((Path(__file__).resolve().parent / "PR63_Config.json").read_text())
    raster = np.zeros((120, 160), np.uint8)
    raster[20:34, 20:34] = 255
    payload = raster.tobytes()
    stream = BytesIO(payload)
    manifest = {
        "id": "synthetic-benchmark",
        "state": "complete",
        "app_sha": "synthetic",
        "mode": {"width": 160, "height": 120, "pixel_format": "GRAY8"},
        "frames": [{
            "index": 0, "offset": 0, "size": len(payload),
            "sha256": sha256(payload).hexdigest(), "host_timestamp_ns": 0,
            "driver_sample": {"delivery_sequence": 1},
        }],
        "result": {},
    }
    report = analyze_recording(
        stream, manifest, int(config["threshold"]), int(config["minimum_area"]),
        int(config["marker_count"]),
    )
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    slim = {
        "recording_id": report["recording_id"],
        "marker_tracking": report["marker_tracking"],
        "departure_candidate_index": report["departure_candidate_index"],
        "frames": [
            {"index": frame["index"], "marker_tracking": frame["marker_tracking"]}
            for frame in report["frames"]
        ],
    }
    (out / "predictions.json").write_text(
        json.dumps(slim, sort_keys=True, separators=(",", ":")), encoding="utf-8"
    )
"""

VALIDATE_TOOL = """
import json
import sys
from pathlib import Path
split = Path(sys.argv[1])
if not (split / "benchmark_v1.1.zip").is_file():
    raise SystemExit("benchmark package missing")
print(json.dumps({"validated": True}))
"""

SCORE_TOOL = """
import json
import sys
from pathlib import Path
from zipfile import ZipFile
from openflight.camera.marker_tracking_benchmark import score
with ZipFile(sys.argv[1]) as bundle:
    benchmark = json.loads(bundle.read("benchmark.json"))
analysis = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
print(json.dumps(score(benchmark, analysis), sort_keys=True, allow_nan=False))
"""

COMPARE_TOOL = """
import json
import sys
from pathlib import Path
bodies = [(Path(path) / "predictions.json").read_bytes() for path in sys.argv[2:]]
if len(set(bodies)) != 1:
    raise SystemExit("nondeterministic predictions")
print(json.dumps({"deterministic": True, "runs": len(bodies)}))
"""


def _synthetic_package(path, config):
    benchmark = {
        "schema_version": 1,
        "evidence_class": "synthetic",
        "recording_id": "synthetic-benchmark",
        "frames": [{"index": 0, "markers": []}],
    }
    labels = BytesIO()
    with ZipFile(labels, "w") as nested:
        nested.writestr("benchmark.json", json.dumps(benchmark))
    with ZipFile(path, "w") as archive:
        archive.writestr("tools/PR63_Config.json", json.dumps(config))
        archive.writestr("tools/replay_pr63_transfer.py", REPLAY_TOOL)
        archive.writestr("tools/validate_transfer.py", VALIDATE_TOOL)
        archive.writestr("tools/score.py", SCORE_TOOL)
        archive.writestr("tools/compare_runs.py", COMPARE_TOOL)
        archive.writestr("A_DEVELOPMENT/benchmark_v1.1.zip", labels.getvalue())
    return sha256(path.read_bytes()).hexdigest()


def test_real_adapter_completes_three_deterministic_synthetic_runs(tmp_path, monkeypatch):
    repo = Path(__file__).resolve().parents[1]
    head = _git_stdout(repo, "rev-parse", "HEAD")
    checkout = tmp_path / "checkout"
    subprocess.run(
        ["git", "clone", "--shared", "--no-checkout", str(repo), str(checkout)],
        check=True, capture_output=True,
    )
    subprocess.run(["git", "-C", str(checkout), "checkout", "--detach", head], check=True, capture_output=True)
    config = {"threshold": 100, "minimum_area": 200, "marker_count": 4}
    archive = tmp_path / "synthetic.zip"
    package_sha = _synthetic_package(archive, config)
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    config_sha = HARNESS.canonical_config_sha256(config)
    digests = []
    for number in range(3):
        out = tmp_path / f"run-{number}"
        status = HARNESS.main([
            str(archive), "--checkout", str(checkout), "--commit", head,
            "--out", str(out), "--frozen-config-sha256", config_sha,
        ])
        assert status == 0
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["verified_openflight_file"].startswith(str(out / "verified_src"))
        assert manifest["snapshot_symlink_count"] >= 16
        prediction = sha256((out / "run_1" / "predictions.json").read_bytes()).hexdigest()
        scored = sha256((out / "run_1" / "score.json").read_bytes()).hexdigest()
        acceptance = sha256((out / "acceptance.json").read_bytes()).hexdigest()
        digests.append((prediction, scored, acceptance, manifest["snapshot_manifest_sha256"]))
    assert len(set(digests)) == 1


def test_packaged_tools_import_siblings_and_config_file_binds_without_git(tmp_path, monkeypatch):
    modules = (
        "ball_contour_extraction",
        "ball_contour_quality",
        "continuous_recording",
        "experimental_face_markers",
        "offline_marker_tracking",
        "windows_media_foundation",
    )

    def files(path):
        package = path / "src" / "openflight"
        camera = package / "camera"
        camera.mkdir(parents=True)
        (package / "__init__.py").write_bytes(b"")
        (camera / "__init__.py").write_bytes(b"")
        for name in modules:
            (camera / f"{name}.py").write_bytes(b"")
        (camera / "recording_observations.py").write_text(
            'FIXTURE = "synthetic-only"\n', encoding="utf-8"
        )

    checkout = tmp_path / "checkout"
    head = _repo_with(checkout, files)
    config = b'{"fixture":"synthetic-only"}\n'
    canonical = HARNESS.canonical_config_sha256({"fixture": "synthetic-only"})
    raw = sha256(config).hexdigest()
    sibling = 'FIXTURE_TOKEN = "synthetic-only"\n'
    validator = (
        "import json, sys\nfrom pathlib import Path\nfrom transfer_input import FIXTURE_TOKEN\n"
        "assert Path(sys.argv[1]).is_dir()\n"
        "print(json.dumps({'validated': FIXTURE_TOKEN == 'synthetic-only'}))\n"
    )
    scorer = (
        "import json, sys\nfrom pathlib import Path\nfrom transfer_input import FIXTURE_TOKEN\n"
        "assert Path(sys.argv[1]).is_file()\n"
        "assert json.loads(Path(sys.argv[2]).read_text())['fixture'] == FIXTURE_TOKEN\n"
        "print(json.dumps({'passed': True}))\n"
    )
    comparator = (
        "import json, sys\nfrom pathlib import Path\nfrom transfer_input import FIXTURE_TOKEN\n"
        "runs = [Path(item) for item in sys.argv[2:]]\n"
        "raw_runs = [(item / 'predictions.json').read_bytes() for item in runs]\n"
        "assert len(set(raw_runs)) == 1 and json.loads(raw_runs[0])['fixture'] == FIXTURE_TOKEN\n"
        "print(json.dumps({'deterministic': True, 'runs': 3}))\n"
    )
    adapter = """
import json, sys
from hashlib import sha256
from pathlib import Path
from types import ModuleType
CONFIG_FILE = "PR63_Config.json"
COMMIT = None
MODULES = ("ball_contour_extraction", "ball_contour_quality", "continuous_recording",
           "experimental_face_markers", "offline_marker_tracking", "recording_observations",
           "windows_media_foundation")

def bind(checkout, pins_path):
    if "openflight" in sys.modules:
        raise ValueError("unexpected preloaded module: openflight")
    pins = json.loads(Path(pins_path).read_text())
    camera = checkout / "src" / "openflight" / "camera"
    for name in MODULES:
        file = name + ".py"
        if pins[file]["sha256"] != sha256((camera / file).read_bytes()).hexdigest():
            raise ValueError("pin mismatch")
    for name, directory in (("openflight", checkout / "src" / "openflight"), ("openflight.camera", camera)):
        package = ModuleType(name)
        package.__path__ = [str(directory)]
        sys.modules[name] = package
    from openflight.camera import recording_observations as observations
    if Path(observations.__file__).resolve() != camera / "recording_observations.py":
        raise ValueError("analyzer escaped the snapshot")
    return observations.FIXTURE

def run(args):
    assert json.loads(Path(__file__).with_name(CONFIG_FILE).read_text()) == {"fixture": "synthetic-only"}
    result = bind(args.checkout, args.snapshot_pins)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "predictions.json").write_text(json.dumps(
        {"fixture": result, "snapshot_bound": args.snapshot_pins is not None}))
"""
    package = tmp_path / "package.zip"
    package_sha = _zip(
        package,
        {
            "tools/PR63_Config.json": config,
            "tools/transfer_input.py": sibling,
            "tools/validate_transfer.py": validator,
            "tools/score.py": scorer,
            "tools/compare_runs.py": comparator,
            "tools/replay_pr63_transfer.py": adapter,
            "A_DEVELOPMENT/benchmark_v1.1.zip": b"not-a-real-benchmark",
        },
    )
    snapshot = tmp_path / "snapshot"
    HARNESS.export_verified_source(checkout, head, snapshot)
    extracted = tmp_path / "extracted"
    HARNESS.extract_archive(package, extracted)
    env = HARNESS.replay_environment()
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    tools = extracted / "tools"
    launch = {"capture_output": True, "text": True, "check": False}
    validated = HARNESS._run_snapshot_tool(
        tools / "validate_transfer.py",
        [extracted / "A_DEVELOPMENT"],
        snapshot,
        cwd,
        env,
        **launch,
    )
    prediction = tmp_path / "one.json"
    prediction.write_text('{"fixture": "synthetic-only"}\n', encoding="utf-8")
    scored = HARNESS._run_snapshot_tool(
        tools / "score.py", [prediction, prediction], snapshot, cwd, env, **launch
    )
    runs = []
    for number in range(3):
        run = tmp_path / f"cmp{number}"
        run.mkdir()
        (run / "predictions.json").write_text(
            '{"fixture": "synthetic-only"}', encoding="utf-8"
        )
        runs.append(run)
    compared = HARNESS._run_snapshot_tool(
        tools / "compare_runs.py", [prediction, *runs], snapshot, cwd, env, **launch
    )
    assert validated.returncode == 0, validated.stderr
    assert scored.returncode == 0, scored.stderr
    assert compared.returncode == 0, compared.stderr
    assert json.loads(validated.stdout) == {"validated": True}
    assert json.loads(scored.stdout) == {"passed": True}
    assert json.loads(compared.stdout) == {"deterministic": True, "runs": 3}
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    out = tmp_path / "out"
    status = HARNESS.main(
        [
            str(package),
            "--checkout",
            str(checkout),
            "--commit",
            head,
            "--out",
            str(out),
            "--frozen-config-sha256",
            canonical,
        ]
    )
    assert status == 0
    acceptance = json.loads((out / "acceptance.json").read_text(encoding="utf-8"))
    assert acceptance == {"deterministic": True, "runs": 3}
    pins = json.loads((out / "snapshot_pins.json").read_text(encoding="utf-8"))
    blob = subprocess.check_output(
        [
            "git",
            "-C",
            str(checkout),
            "show",
            f"{head}:src/openflight/camera/recording_observations.py",
        ],
    )
    assert pins["recording_observations.py"]["sha256"] == sha256(blob).hexdigest()
    assert not (out / "verified_src" / ".git").exists()
    rejected = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            HARNESS.REPLAY,
            str(tools),
            head,
            str(checkout),
            str(extracted / "A_DEVELOPMENT"),
            str(out / "direct"),
            "A",
            "0" * 64,
            raw,
            str(snapshot),
        ],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert rejected.returncode == 1
    assert "SHA-256 mismatch" in rejected.stderr
    assert not (out / "direct" / "predictions.json").exists()


PIN_MODULES = (
    "ball_contour_extraction.py",
    "ball_contour_quality.py",
    "continuous_recording.py",
    "experimental_face_markers.py",
    "offline_marker_tracking.py",
    "recording_observations.py",
    "windows_media_foundation.py",
)

EXACT_PIN_ADAPTER = """
import json
from hashlib import sha256
from pathlib import Path
CONFIG_FILE = "PR63_Config.json"
MODULES = (
    "ball_contour_extraction", "ball_contour_quality", "continuous_recording",
    "experimental_face_markers", "offline_marker_tracking", "recording_observations",
    "windows_media_foundation",
)

def bind(checkout, pins_path):
    camera = checkout / "src/openflight/camera"
    blobs = {
        name + ".py": sha256((camera / (name + ".py")).read_bytes()).hexdigest()
        for name in MODULES
    }
    verified = json.loads(Path(pins_path).read_text(encoding="utf-8"))
    supplied = {name: entry["sha256"] for name, entry in verified.items()}
    if blobs != supplied:
        extra = sorted(supplied.keys() - blobs.keys())
        missing = sorted(blobs.keys() - supplied.keys())
        raise ValueError(f"source snapshot hash mismatch extra={extra} missing={missing}")
    return sorted(blobs)

def run(args):
    assert json.loads(Path(__file__).with_name(CONFIG_FILE).read_text())["fixture"] == "synthetic-only"
    received = bind(args.checkout, args.snapshot_pins)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "predictions.json").write_text(
        json.dumps({"fixture": "synthetic-only", "pins": received}, sort_keys=True),
        encoding="utf-8",
    )
"""

EXACT_PIN_VALIDATOR = """import sys
from pathlib import Path
assert (Path(sys.argv[1]) / "benchmark_v1.1.zip").is_file()
print('{"validated": true}')
"""

EXACT_PIN_SCORER = """import json, sys
from pathlib import Path
result = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
assert result["fixture"] == "synthetic-only" and len(result["pins"]) == 7
print('{"passed": true}')
"""

EXACT_PIN_COMPARATOR = """import json, sys
from pathlib import Path
runs = list(map(Path, sys.argv[2:]))
assert len(runs) == 3
assert len({(run / "predictions.json").read_bytes() for run in runs}) == 1
print('{"deterministic": true, "runs": 3}')
"""


def _pin_checkout(path, *, extra, omit=None):
    def files(root):
        package = root / "src" / "openflight"
        camera = package / "camera"
        camera.mkdir(parents=True)
        (package / "__init__.py").write_bytes(b"")
        for name in PIN_MODULES:
            if name != omit:
                (camera / name).write_text("# inert fixture\n", encoding="utf-8")
        if extra:
            (camera / "fixture_unrelated.py").write_text(
                "# unrelated inert fixture\n", encoding="utf-8"
            )

    return _repo_with(path, files)


def _exact_pin_package(path):
    config = '{"fixture": "synthetic-only"}\n'
    return _zip(
        path,
        {
            "tools/PR63_Config.json": config,
            "tools/replay_pr63_transfer.py": EXACT_PIN_ADAPTER,
            "tools/validate_transfer.py": EXACT_PIN_VALIDATOR,
            "tools/score.py": EXACT_PIN_SCORER,
            "tools/compare_runs.py": EXACT_PIN_COMPARATOR,
            "A_DEVELOPMENT/benchmark_v1.1.zip": b"inert",
        },
    )


def test_snapshot_pins_are_exactly_the_seven_adapter_modules(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    head = _pin_checkout(checkout, extra=True)
    package = tmp_path / "package.zip"
    package_sha = _exact_pin_package(package)
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    out = tmp_path / "out"
    status = HARNESS.main(
        [
            str(package),
            "--checkout",
            str(checkout),
            "--commit",
            head,
            "--out",
            str(out),
            "--frozen-config-sha256",
            HARNESS.canonical_config_sha256({"fixture": "synthetic-only"}),
        ]
    )
    assert status == 0
    pins = json.loads((out / "snapshot_pins.json").read_text(encoding="utf-8"))
    assert list(pins) == sorted(PIN_MODULES)
    for name in PIN_MODULES:
        blob = subprocess.check_output(
            ["git", "-C", str(checkout), "show", f"{head}:src/openflight/camera/{name}"],
        )
        assert pins[name] == {"sha256": sha256(blob).hexdigest()}
    extra = out / "verified_src" / "src" / "openflight" / "camera" / "fixture_unrelated.py"
    tracked = subprocess.check_output(
        ["git", "-C", str(checkout), "show", f"{head}:src/openflight/camera/fixture_unrelated.py"],
    )
    assert extra.read_bytes() == tracked
    assert "fixture_unrelated.py" not in pins
    assert json.loads((out / "acceptance.json").read_text(encoding="utf-8")) == {
        "deterministic": True,
        "runs": 3,
    }


def test_missing_adapter_module_refuses_snapshot_pins(tmp_path, monkeypatch, capfd):
    checkout = tmp_path / "checkout"
    head = _pin_checkout(checkout, extra=False, omit="windows_media_foundation.py")
    package = tmp_path / "package.zip"
    package_sha = _exact_pin_package(package)
    monkeypatch.setattr(HARNESS, "PACKAGE_SHA", package_sha)
    out = tmp_path / "out"
    with pytest.raises(subprocess.CalledProcessError):
        HARNESS.main(
            [
                str(package),
                "--checkout",
                str(checkout),
                "--commit",
                head,
                "--out",
                str(out),
                "--frozen-config-sha256",
                HARNESS.canonical_config_sha256({"fixture": "synthetic-only"}),
            ]
        )
    captured = capfd.readouterr()
    assert "snapshot pins missing required camera modules" in captured.err
    assert "windows_media_foundation.py" in captured.err
    assert not list(out.glob("run_*/predictions.json"))
    assert (out / "verified_src" / "src" / "openflight" / "camera" / "recording_observations.py").is_file()
