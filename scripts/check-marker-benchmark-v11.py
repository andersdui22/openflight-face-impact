"""Run independent, fail-closed acceptance with a locally supplied transfer ZIP.

The runner refuses a checkout that is not the git worktree root, whose
``git rev-parse HEAD`` is not ``--commit``, or whose strict porcelain status is
non-empty. It also refuses a transfer archive whose SHA-256 is not the pinned
package digest, and it verifies the canonical SHA-256 of the exact file replay
reads, ``tools/PR63_Config.json``, against ``--frozen-config-sha256``.
"""

import argparse
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
from pathlib import Path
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
isolated = Path(sys.argv[9]).resolve()
source = (isolated / "src").resolve()
if not source.is_dir() or not source.is_relative_to(isolated):
    raise SystemExit("verified source snapshot is missing")
import site
checkout_root = Path(sys.argv[3]).resolve()
blocked = {"", str(checkout_root), str(checkout_root / "src"), str(source)}
try:
    blocked.add(str(Path(site.getusersitepackages()).resolve()))
except Exception:
    pass
sys.path[:] = [
    entry for entry in sys.path
    if entry not in blocked and str(Path(entry).resolve()) not in blocked
]
sys.path.insert(0, str(source))
import openflight
import openflight.camera.recording_observations as _observations
_origin = Path(openflight.__file__).resolve()
_observed = Path(_observations.__file__).resolve()
if not _origin.is_relative_to(source / "openflight") or not _observed.is_relative_to(source / "openflight"):
    raise SystemExit("openflight import escaped the verified snapshot")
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
    checkout=isolated, split=Path(sys.argv[4]), out=Path(sys.argv[5]),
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


def _reject_symlink_path(path):
    supplied = Path(path)
    if not supplied.is_absolute():
        supplied = supplied.absolute()
    if supplied.is_symlink():
        raise HarnessIntegrityError("checkout path contains a symlink")
    current = Path(supplied.anchor)
    for part in supplied.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise HarnessIntegrityError("checkout path contains a symlink")
    return supplied.resolve()


def verify_worktree_root(checkout):
    """Require ``checkout`` to be the resolved root of its git worktree."""
    checkout = _reject_symlink_path(checkout)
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
        "core.fsmonitor=false",
        "-c",
        "core.untrackedCache=false",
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
    verify_index_flags(checkout)


def verify_index_flags(checkout):
    """Reject assume-unchanged and skip-worktree index entries."""
    listing = _git(
        checkout,
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.untrackedCache=false",
        "ls-files",
        "-v",
        failure="working tree cannot be inspected",
    )
    for line in listing.splitlines():
        if not line:
            continue
        tag = line[0]
        if tag == "S" or tag.islower():
            raise HarnessIntegrityError("git index hides tracked files")


def verified_tree_sha(checkout, commit):
    """Return the tree object id stored for ``commit``."""
    return _git(checkout, "rev-parse", f"{commit}^{{tree}}").strip()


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


def _normalize_member(info):
    raw = info.filename
    if "\\" in raw or raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise HarnessIntegrityError("benchmark package path escapes the archive root")
    parts = Path(raw).parts
    if ".." in parts:
        raise HarnessIntegrityError("benchmark package path escapes the archive root")
    return "/".join(part for part in parts if part not in {"", "."})


def extract_archive(archive, root):
    """Extract a transfer ZIP whose members stay inside ``root``."""
    root = Path(root).resolve()
    try:
        package = ZipFile(archive)
    except BadZipFile as error:
        raise HarnessIntegrityError("benchmark package cannot be read") from error
    try:
        if package.testzip() is not None:
            raise HarnessIntegrityError("transfer ZIP CRC mismatch")
        seen = set()
        configs = []
        for info in package.infolist():
            if info.is_dir():
                continue
            name = _normalize_member(info)
            if not name:
                continue
            if name in seen:
                raise HarnessIntegrityError("benchmark package has a duplicate member")
            seen.add(name)
            if _zip_member_is_link(info):
                raise HarnessIntegrityError("benchmark package contains a symlink")
            if name == "frozen_config.json" or name.endswith("/frozen_config.json"):
                raise HarnessIntegrityError("ambiguous frozen configuration")
            if Path(name).name == "PR63_Config.json":
                configs.append(name)
        if configs != [PR63_CONFIG_PATH]:
            raise HarnessIntegrityError("ambiguous or missing PR63 configuration")
        package.extractall(root)
    finally:
        package.close()


def open_verified_archive(source, expected, stage_dir):
    """Copy the archive, hash one read-only handle, and rewind that handle."""
    source = Path(source)
    if source.is_symlink() or not source.is_file():
        raise HarnessIntegrityError("benchmark package is not a regular file")
    stage_dir.mkdir(mode=0o700)
    staged = stage_dir / "transfer.zip"
    shutil.copyfile(source, staged)
    os.chmod(staged, 0o400)
    handle = staged.open("rb")
    try:
        digest = hashlib.sha256()
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
        if digest.hexdigest() != _expected_sha256(expected, "package"):
            raise HarnessIntegrityError("benchmark package SHA-256 mismatch")
        handle.seek(0)
    except Exception:
        handle.close()
        raise
    return handle, digest.hexdigest()


def export_verified_source(checkout, commit, dest):
    """Export ``commit`` from the object store into a fresh snapshot."""
    proc = subprocess.run(
        ["git", "-C", str(checkout), "archive", "--format=tar", commit],
        check=False,
        capture_output=True,
        env=_git_env(),
    )
    if proc.returncode != 0 or not proc.stdout:
        raise HarnessIntegrityError("verified source archive failed")
    dest.mkdir(mode=0o700)
    _extract_verified_tar(proc.stdout, dest)
    os.chmod(dest, 0o700)
    return dest


def _extract_verified_tar(payload, dest):
    dest = dest.resolve()
    seen = set()
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as archive:
        for member in archive.getmembers():
            raw = member.name.replace("\\", "/")
            if raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
                raise HarnessIntegrityError("verified source path escapes the snapshot")
            parts = [part for part in Path(raw).parts if part not in {"", "."}]
            if ".." in parts or not parts:
                raise HarnessIntegrityError("verified source path escapes the snapshot")
            if member.issym() or member.islnk() or not (member.isdir() or member.isfile()):
                raise HarnessIntegrityError("verified source member is not a regular file")
            relative = "/".join(parts)
            if relative in seen:
                raise HarnessIntegrityError("verified source archive has a duplicate path")
            seen.add(relative)
            target = dest.joinpath(*parts)
            if not target.resolve().is_relative_to(dest):
                raise HarnessIntegrityError("verified source path escapes the snapshot")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            stream = archive.extractfile(member)
            if stream is None:
                raise HarnessIntegrityError("verified source member cannot be read")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("wb") as handle:
                handle.write(stream.read())
            os.chmod(target, 0o600)
    os.chmod(dest, 0o700)


def replay_environment():
    """Return the only environment the replay interpreter may see."""
    allowed = (
        "PATH",
        "SYSTEMROOT",
        "COMSPEC",
        "TEMP",
        "TMP",
        "TMPDIR",
        "HOME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "USER",
        "LOGNAME",
    )
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    return env


def probe_runtime(isolated_src, cwd):
    """Import the snapshot under ``python -I`` and record where it resolved."""
    script = """
import json, sys
from pathlib import Path
source = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(source))
import openflight
import openflight.camera.recording_observations as observations
origin = Path(openflight.__file__).resolve()
observed = Path(observations.__file__).resolve()
if not origin.is_relative_to(source / "openflight") or not observed.is_relative_to(source / "openflight"):
    raise SystemExit("openflight import escaped the verified snapshot")
info = {
    "python_executable": sys.executable,
    "python_version": sys.version.split()[0],
    "sys_prefix": sys.prefix,
    "verified_openflight_file": str(origin),
}
for name in ("numpy", "cv2"):
    try:
        module = __import__(name)
    except Exception:
        info[name + "_file"] = None
    else:
        info[name + "_file"] = getattr(module, "__file__", None)
print(json.dumps(info))
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", script, str(isolated_src / "src")],
        cwd=cwd,
        env=replay_environment(),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise HarnessIntegrityError("replay runtime import escaped the verified snapshot")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise HarnessIntegrityError(
            "replay runtime import escaped the verified snapshot"
        ) from error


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


def write_run_manifest(output, *, commit, package_digest, config_identity, source, runtime):
    """Record the verified digests before the benchmark runs."""
    document = {
        "commit": commit,
        "package_sha256": package_digest,
        "frozen_config_path": config_identity["frozen_config_path"],
        "frozen_config_sha256": config_identity["frozen_config_sha256"],
        "frozen_config_raw_sha256": config_identity["frozen_config_raw_sha256"],
        "worktree": "clean",
        "verified_commit": source["verified_commit"],
        "verified_tree_sha": source["verified_tree_sha"],
        "isolated_source_root": source["isolated_source_root"],
        "source_snapshot_mode": source["source_snapshot_mode"],
        "isolated_cwd": source["isolated_cwd"],
        "python_executable": runtime["python_executable"],
        "python_version": runtime["python_version"],
        "sys_prefix": runtime["sys_prefix"],
        "verified_openflight_file": runtime["verified_openflight_file"],
        "numpy_file": runtime.get("numpy_file"),
        "cv2_file": runtime.get("cv2_file"),
    }
    (output / "manifest.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def run_benchmark(args, output, root, env):
    """Score three replays after the integrity manifest has been written."""
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert_bound_config(root, manifest)
    isolated = output / manifest["isolated_source_root"]
    cwd = output / manifest["isolated_cwd"]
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
                "-I",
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
                str(isolated),
            ],
            check=True,
            cwd=cwd,
            env=replay_environment(),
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
    try:
        checkout = verify_worktree_root(args.checkout)
        head = verify_git_head(checkout, args.commit)
        tree = verified_tree_sha(checkout, head)
        verify_clean_worktree(checkout)
    except HarnessIntegrityError as error:
        parser.error(str(error))
    output = args.out.resolve()
    git_root = Path(__file__).resolve().parents[1]
    if any(output.is_relative_to(root) for root in (checkout, git_root)):
        parser.error("keep outputs outside the repository and checkout")
    handle = None
    try:
        stage = output.parent / f".{output.name}.stage"
        handle, digest = open_verified_archive(args.archive, PACKAGE_SHA, stage)
        output.mkdir(mode=0o700, parents=True, exist_ok=False)
        kept = output / "package-stage"
        kept.mkdir(mode=0o700)
        os.rename(stage / "transfer.zip", kept / "transfer.zip")
        isolated = export_verified_source(checkout, head, output / "verified_src")
        extracted = output / "extracted_package"
        extracted.mkdir(mode=0o700)
        extract_archive(handle, extracted)
        config_identity = verify_pr63_config(extracted, args.frozen_config_sha256)
        cwd = output / "replay_cwd"
        cwd.mkdir(mode=0o700)
        runtime = probe_runtime(isolated, cwd)
        write_run_manifest(
            output,
            commit=head,
            package_digest=digest,
            config_identity=config_identity,
            source={
                "verified_commit": head,
                "verified_tree_sha": tree,
                "isolated_source_root": "verified_src",
                "source_snapshot_mode": "git-archive",
                "isolated_cwd": "replay_cwd",
            },
            runtime=runtime,
        )
        if stage.exists():
            stage.rmdir()
        return run_benchmark(args, output, extracted, replay_environment())
    except HarnessIntegrityError as error:
        if handle is not None and not handle.closed:
            handle.close()
            handle = None
        shutil.rmtree(stage, ignore_errors=True)
        parser.error(str(error))
    finally:
        if handle is not None and not handle.closed:
            handle.close()


if __name__ == "__main__":
    sys.exit(main())
