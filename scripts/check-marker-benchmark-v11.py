"""Run independent, fail-closed acceptance with a locally supplied transfer ZIP.

The runner refuses a checkout whose ``git rev-parse HEAD`` is not ``--commit``,
a worktree whose ``git status --porcelain`` is non-empty, a transfer archive
whose SHA-256 is not the pinned package digest, and a frozen configuration
whose canonical SHA-256 is not ``--frozen-config-sha256``.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

PACKAGE_SHA = "6b98b97b6a5b8d9e03a03ded1b7faa35036196251780aa2fe2f1a2b88796b223"
FROZEN_CONFIG_NAME = "frozen_config.json"
REPLAY = """
import argparse
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import replay_pr63_transfer as replay
replay.COMMIT = sys.argv[2]
replay.run(argparse.Namespace(
    checkout=Path(sys.argv[3]), split=Path(sys.argv[4]), out=Path(sys.argv[5]),
    stress_test=sys.argv[6] == 'B', snapshot_pins=None,
))
"""


class HarnessIntegrityError(Exception):
    """The benchmark inputs failed a fail-closed integrity check."""


def _git_env():
    env = os.environ.copy()
    env.pop("GIT_DIR", None)
    env.pop("GIT_WORK_TREE", None)
    return env


def _git(checkout, *args):
    try:
        result = subprocess.run(
            ["git", "-C", str(checkout), *args],
            check=False,
            capture_output=True,
            text=True,
            env=_git_env(),
        )
    except OSError as error:
        raise HarnessIntegrityError("git HEAD cannot be resolved") from error
    if result.returncode != 0:
        raise HarnessIntegrityError("git HEAD cannot be resolved")
    return result.stdout


def verify_git_head(checkout, commit):
    """Return HEAD when ``git rev-parse HEAD`` equals ``commit``."""
    if not isinstance(commit, str) or not commit.strip():
        raise HarnessIntegrityError("git HEAD cannot be resolved")
    head = _git(checkout, "rev-parse", "HEAD").strip()
    if not head or head != commit.strip():
        raise HarnessIntegrityError("git HEAD does not match --commit")
    return head


def verify_clean_worktree(checkout):
    """Reject any modified, staged, or untracked path."""
    try:
        result = subprocess.run(
            ["git", "-C", str(checkout), "status", "--porcelain"],
            check=False,
            capture_output=True,
            text=True,
            env=_git_env(),
        )
    except OSError as error:
        raise HarnessIntegrityError("working tree cannot be inspected") from error
    if result.returncode != 0:
        raise HarnessIntegrityError("working tree cannot be inspected")
    if result.stdout.strip():
        raise HarnessIntegrityError("dirty working tree")


def _expected_sha256(value, label):
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(char not in "0123456789abcdefABCDEF" for char in value)
    ):
        raise HarnessIntegrityError(f"expected {label} SHA-256 is invalid")
    return value.lower()


def package_sha256(path):
    """Return the SHA-256 digest of a benchmark package file."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_package_sha256(path, expected):
    """Fail closed unless the package bytes match ``expected``."""
    expected = _expected_sha256(expected, "package")
    try:
        digest = package_sha256(path)
    except OSError as error:
        raise HarnessIntegrityError("benchmark package cannot be read") from error
    if digest != expected:
        raise HarnessIntegrityError("benchmark package SHA-256 mismatch")
    return digest


def canonical_config_sha256(config):
    """Hash a JSON object with sorted keys and compact separators."""
    if not isinstance(config, dict):
        raise HarnessIntegrityError("frozen configuration must be a JSON object")
    try:
        encoded = json.dumps(
            config,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise HarnessIntegrityError("frozen configuration is not canonical JSON") from error
    return hashlib.sha256(encoded).hexdigest()


def verify_frozen_config_sha256(config, expected):
    """Fail closed unless the canonical configuration hash matches ``expected``."""
    expected = _expected_sha256(expected, "frozen configuration")
    digest = canonical_config_sha256(config)
    if digest != expected:
        raise HarnessIntegrityError("frozen configuration SHA-256 mismatch")
    return digest


def read_frozen_config(path):
    """Load the transfer's frozen configuration object."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise HarnessIntegrityError("frozen configuration cannot be read") from error
    if not isinstance(document, dict):
        raise HarnessIntegrityError("frozen configuration must be a JSON object")
    return document


def write_run_manifest(output, *, commit, package_digest, frozen_config_digest):
    """Record the verified digests before the benchmark runs."""
    document = {
        "commit": commit,
        "package_sha256": package_digest,
        "frozen_config_sha256": frozen_config_digest,
        "worktree": "clean",
    }
    (output / "manifest.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def extract_archive(archive, root):
    try:
        with ZipFile(archive) as package:
            if package.testzip() is not None:
                raise HarnessIntegrityError("transfer ZIP CRC mismatch")
            package.extractall(root)
    except BadZipFile as error:
        raise HarnessIntegrityError("benchmark package cannot be read") from error


def run_benchmark(args, output, root, env):
    """Score three replays after the integrity manifest has been written."""
    tools = root / "tools"
    split = root / ("A_DEVELOPMENT" if args.split == "A" else "B_STRESS_DO_NOT_TUNE")
    benchmark = split / "benchmark_v1.1.zip"
    run_paths = [output / f"run_{number}" for number in range(1, 4)]
    with (output / "integrity.json").open("wb") as stream:
        subprocess.run(
            [sys.executable, tools / "validate_transfer.py", split],
            check=True,
            stdout=stream,
            env=env,
        )
    score_status = []
    for run_path in run_paths:
        subprocess.run(
            [
                sys.executable,
                "-c",
                REPLAY,
                tools,
                args.commit,
                args.checkout.resolve(),
                split,
                run_path,
                args.split,
            ],
            check=True,
            env=env,
        )
        with (run_path / "score.json").open("wb") as stream:
            result = subprocess.run(
                [sys.executable, tools / "score.py", benchmark, run_path / "predictions.json"],
                stdout=stream,
                env=env,
                check=False,
            )
        score_status.append(result.returncode)
    with (output / "acceptance.json").open("wb") as stream:
        result = subprocess.run(
            [sys.executable, tools / "compare_runs.py", benchmark, *run_paths],
            stdout=stream,
            env=env,
            check=False,
        )
    return 0 if result.returncode == 0 and not any(score_status) else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--commit", required=True, help="exact clean source commit to evaluate")
    parser.add_argument("--out", type=Path, required=True, help="new private output directory")
    parser.add_argument("--split", choices=("A", "B"), default="A")
    parser.add_argument(
        "--stress-test", action="store_true", help="run B only after freezing A changes"
    )
    parser.add_argument(
        "--frozen-config-sha256",
        required=True,
        help="expected canonical SHA-256 of transfer frozen_config.json",
    )
    args = parser.parse_args(argv)
    if args.split == "B" and not args.stress_test:
        parser.error("B requires --stress-test")
    checkout = args.checkout.resolve()
    try:
        head = verify_git_head(checkout, args.commit)
        verify_clean_worktree(checkout)
        digest = verify_package_sha256(args.archive, PACKAGE_SHA)
    except HarnessIntegrityError as error:
        parser.error(str(error))
    output = args.out.resolve()
    git_root = Path(__file__).resolve().parents[1]
    if any(output.is_relative_to(root) for root in (checkout, git_root)):
        parser.error("keep outputs outside the repository and checkout")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    env = {
        **os.environ,
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
    }
    with TemporaryDirectory() as directory:
        root = Path(directory)
        try:
            extract_archive(args.archive, root)
            config_digest = verify_frozen_config_sha256(
                read_frozen_config(root / FROZEN_CONFIG_NAME),
                args.frozen_config_sha256,
            )
        except HarnessIntegrityError as error:
            parser.error(str(error))
        write_run_manifest(
            output,
            commit=head,
            package_digest=digest,
            frozen_config_digest=config_digest,
        )
        return run_benchmark(args, output, root, env)


if __name__ == "__main__":
    sys.exit(main())
