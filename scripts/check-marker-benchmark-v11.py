"""Run independent, fail-closed acceptance with a locally supplied transfer ZIP.

The runner refuses a checkout that is not the git worktree root, whose
``git rev-parse HEAD`` is not ``--commit``, or whose strict porcelain status is
non-empty. It also refuses a transfer archive whose SHA-256 is not the pinned
package digest, and it verifies the canonical SHA-256 of the exact file replay
reads, ``tools/PR63_Config.json``, against ``--frozen-config-sha256``.
"""

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

PACKAGE_SHA = "6b98b97b6a5b8d9e03a03ded1b7faa35036196251780aa2fe2f1a2b88796b223"
PR63_CONFIG_PATH = "tools/PR63_Config.json"
REPLAY = """
import hashlib
import json
import sys
from pathlib import Path

tools = Path(sys.argv[1]).resolve()
root = tools.parent.resolve()
config_path = tools / "PR63_Config.json"
if config_path.is_symlink() or not config_path.is_file():
    raise SystemExit("frozen configuration is not a regular file")
resolved = config_path.resolve()
if resolved.parent != tools or not resolved.is_relative_to(root):
    raise SystemExit("frozen configuration escapes the archive root")
raw = config_path.read_bytes()
if hashlib.sha256(raw).hexdigest() != sys.argv[8]:
    raise SystemExit("frozen configuration raw SHA-256 mismatch")
document = json.loads(raw.decode("utf-8"))
if not isinstance(document, dict):
    raise SystemExit("frozen configuration must be a JSON object")
canonical = json.dumps(
    document, sort_keys=True, separators=(",", ":"), allow_nan=False,
).encode("utf-8")
if hashlib.sha256(canonical).hexdigest() != sys.argv[7]:
    raise SystemExit("frozen configuration SHA-256 mismatch")
sys.path.insert(0, str(tools))
import replay_pr63_transfer as replay
expected = config_path.resolve()
for name in ("CONFIG_PATH", "PR63_CONFIG"):
    value = getattr(replay, name, None)
    if value is not None and Path(value).resolve() != expected:
        raise SystemExit("replay config path mismatch")
implied = Path(replay.__file__).resolve().parent / "PR63_Config.json"
if implied.is_symlink() or implied.resolve() != expected:
    raise SystemExit("replay config path mismatch")
if hashlib.sha256(config_path.read_bytes()).hexdigest() != sys.argv[8]:
    raise SystemExit("frozen configuration tampered before replay")
replay.COMMIT = sys.argv[2]
replay.run(__import__("argparse").Namespace(
    checkout=Path(sys.argv[3]), split=Path(sys.argv[4]), out=Path(sys.argv[5]),
    stress_test=sys.argv[6] == "B", snapshot_pins=None,
))
"""


class HarnessIntegrityError(Exception):
    """The benchmark inputs failed a fail-closed integrity check."""


def _git_env():
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _git(checkout, *args, failure="git HEAD cannot be resolved"):
    try:
        result = subprocess.run(
            ["git", "-C", str(checkout), *args],
            check=False,
            capture_output=True,
            text=True,
            errors="surrogateescape",
            env=_git_env(),
        )
    except (OSError, UnicodeError) as error:
        raise HarnessIntegrityError(failure) from error
    if result.returncode != 0:
        raise HarnessIntegrityError(failure)
    return result.stdout


def verify_worktree_root(checkout):
    """Require ``checkout`` to be the resolved root of its git worktree."""
    checkout = Path(checkout).resolve()
    inside = _git(checkout, "rev-parse", "--is-inside-work-tree").strip()
    if inside != "true":
        raise HarnessIntegrityError("checkout is not a git worktree")
    toplevel = Path(_git(checkout, "rev-parse", "--show-toplevel").strip()).resolve()
    if toplevel != checkout:
        raise HarnessIntegrityError("checkout is not the git worktree root")
    return checkout


def verify_git_head(checkout, commit):
    """Return HEAD when ``git rev-parse HEAD`` equals ``commit``."""
    if not isinstance(commit, str) or not commit.strip():
        raise HarnessIntegrityError("git HEAD cannot be resolved")
    checkout = verify_worktree_root(checkout)
    head = _git(checkout, "rev-parse", "HEAD").strip()
    if not head or head != commit.strip():
        raise HarnessIntegrityError("git HEAD does not match --commit")
    return head


def verify_clean_worktree(checkout):
    """Reject any modified, staged, or untracked path git status can see.

    ``--untracked-files=all`` still hides paths matched by a tracked
    ``.gitignore`` or by ``.git/info/exclude``. Paths outside ``checkout``
    are not inspected.
    """
    checkout = verify_worktree_root(checkout)
    command = [
        "git",
        "-C",
        str(checkout),
        "-c",
        "status.showUntrackedFiles=all",
        "-c",
        "core.excludesFile=",
        "-c",
        "diff.ignoreSubmodules=none",
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--no-renames",
    ]
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            errors="surrogateescape",
            env=_git_env(),
        )
    except (OSError, UnicodeError) as error:
        raise HarnessIntegrityError("working tree cannot be inspected") from error
    if result.returncode != 0:
        raise HarnessIntegrityError("working tree cannot be inspected")
    if result.stdout:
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


def _zip_member_is_link(info):
    return stat.S_ISLNK(info.external_attr >> 16)


def extract_archive(archive, root):
    """Extract a transfer ZIP whose members stay inside ``root``."""
    root = Path(root).resolve()
    try:
        with ZipFile(archive) as package:
            if package.testzip() is not None:
                raise HarnessIntegrityError("transfer ZIP CRC mismatch")
            for info in package.infolist():
                name = info.filename.replace("\\", "/")
                parts = Path(name).parts
                if name.startswith("/") or ".." in parts:
                    raise HarnessIntegrityError("benchmark package path escapes the archive root")
                if _zip_member_is_link(info):
                    raise HarnessIntegrityError("benchmark package contains a symlink")
            package.extractall(root)
    except BadZipFile as error:
        raise HarnessIntegrityError("benchmark package cannot be read") from error


def _regular_file_inside(root, relative):
    current = root
    for part in Path(relative).parts:
        if part in {"", ".", ".."}:
            raise HarnessIntegrityError("frozen configuration escapes the archive root")
        current = current / part
        if current.is_symlink():
            raise HarnessIntegrityError("frozen configuration is not a regular file")
    if not current.is_file():
        raise HarnessIntegrityError("frozen configuration cannot be read")
    resolved = current.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise HarnessIntegrityError("frozen configuration escapes the archive root")
    return current


def verify_pr63_config(root, expected):
    """Verify the exact ``tools/PR63_Config.json`` replay reads.

    The expected digest is the caller-supplied ``--frozen-config-sha256``.
    It is never taken from a file inside the archive.
    """
    root = Path(root).resolve()
    pr63_paths = []
    frozen_paths = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        kept = []
        for dirname in dirnames:
            entry = base / dirname
            if entry.is_symlink():
                if entry.relative_to(root).as_posix() == "tools":
                    raise HarnessIntegrityError("frozen configuration is not a regular file")
            else:
                kept.append(dirname)
        dirnames[:] = kept
        for name in filenames:
            relative = (base / name).relative_to(root).as_posix()
            if name == "PR63_Config.json":
                pr63_paths.append(relative)
            if name == "frozen_config.json":
                frozen_paths.append(relative)
    if pr63_paths != [PR63_CONFIG_PATH]:
        raise HarnessIntegrityError("ambiguous or missing PR63 configuration")
    if frozen_paths:
        raise HarnessIntegrityError("ambiguous frozen configuration")
    config_path = _regular_file_inside(root, PR63_CONFIG_PATH)
    try:
        raw = config_path.read_bytes()
        document = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise HarnessIntegrityError("frozen configuration cannot be read") from error
    return {
        "frozen_config_path": PR63_CONFIG_PATH,
        "frozen_config_sha256": verify_frozen_config_sha256(document, expected),
        "frozen_config_raw_sha256": hashlib.sha256(raw).hexdigest(),
    }


def assert_bound_config(root, identity):
    """Re-check the verified file immediately before replay."""
    current = verify_pr63_config(root, identity["frozen_config_sha256"])
    if (
        current["frozen_config_path"] != identity["frozen_config_path"]
        or current["frozen_config_raw_sha256"] != identity["frozen_config_raw_sha256"]
        or current["frozen_config_sha256"] != identity["frozen_config_sha256"]
    ):
        raise HarnessIntegrityError("frozen configuration tampered before replay")
    return current


def write_run_manifest(output, *, commit, package_digest, config_identity):
    """Record the verified digests before the benchmark runs."""
    document = {
        "commit": commit,
        "package_sha256": package_digest,
        "frozen_config_path": config_identity["frozen_config_path"],
        "frozen_config_sha256": config_identity["frozen_config_sha256"],
        "frozen_config_raw_sha256": config_identity["frozen_config_raw_sha256"],
        "worktree": "clean",
    }
    (output / "manifest.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def run_benchmark(args, output, root, env):
    """Score three replays after the integrity manifest has been written."""
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert_bound_config(root, manifest)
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
        assert_bound_config(root, manifest)
        subprocess.run(
            [
                sys.executable,
                "-c",
                REPLAY,
                str(tools),
                args.commit,
                str(args.checkout.resolve()),
                str(split),
                str(run_path),
                args.split,
                manifest["frozen_config_sha256"],
                manifest["frozen_config_raw_sha256"],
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
    """Verify harness integrity, then run the private benchmark."""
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
        help="expected canonical SHA-256 of tools/PR63_Config.json",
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
            config_identity = verify_pr63_config(root, args.frozen_config_sha256)
        except HarnessIntegrityError as error:
            parser.error(str(error))
        write_run_manifest(
            output,
            commit=head,
            package_digest=digest,
            config_identity=config_identity,
        )
        return run_benchmark(args, output, root, env)


if __name__ == "__main__":
    sys.exit(main())
