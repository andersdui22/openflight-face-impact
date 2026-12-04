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
import posixpath
import shutil
import stat
import subprocess
import sys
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
sys.path.insert(0, str(tools))
sys.path.insert(0, str(source))
import replay_pr63_transfer as replay
module_dir = Path(replay.__file__).resolve().parent
located = getattr(replay, "CONFIG_PATH", None)
if located is None and getattr(replay, "CONFIG_FILE", None):
    located = module_dir / str(replay.CONFIG_FILE)
if located is None:
    raise SystemExit("replay config path mismatch")
actual = Path(located).resolve()
if actual != config_path.resolve() or module_dir != tools:
    raise SystemExit("replay config path mismatch")
used = actual.read_bytes()
if hashlib.sha256(used).hexdigest() != sys.argv[8]:
    raise SystemExit("frozen configuration raw SHA-256 mismatch")
used_document = json.loads(used.decode("utf-8"))
if not isinstance(used_document, dict):
    raise SystemExit("frozen configuration must be a JSON object")
used_canonical = json.dumps(
    used_document, sort_keys=True, separators=(",", ":"), allow_nan=False,
).encode("utf-8")
if hashlib.sha256(used_canonical).hexdigest() != sys.argv[7]:
    raise SystemExit("frozen configuration SHA-256 mismatch")
loaded = getattr(replay, "PR63_CONFIG", None)
if isinstance(loaded, dict):
    loaded_bytes = json.dumps(
        loaded, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    if hashlib.sha256(loaded_bytes).hexdigest() != sys.argv[7]:
        raise SystemExit("replay loaded configuration mismatch")
elif loaded is not None and Path(loaded).resolve() != actual:
    raise SystemExit("replay config path mismatch")
pins_path = None
if not (isolated / ".git").exists():
    import subprocess
    worktree = subprocess.run(
        ["git", "--no-replace-objects", "-C", sys.argv[3], "rev-parse", "--is-inside-work-tree"],
        capture_output=True, text=True,
    )
    if worktree.returncode != 0 or worktree.stdout.strip() != "true":
        listing = b""
    else:
        listing = subprocess.check_output(
            ["git", "--no-replace-objects", "-C", sys.argv[3], "ls-tree", "-r", "-z", sys.argv[2]],
        )
    required = (
        "ball_contour_extraction.py",
        "ball_contour_quality.py",
        "continuous_recording.py",
        "experimental_face_markers.py",
        "offline_marker_tracking.py",
        "recording_observations.py",
        "windows_media_foundation.py",
    )
    pins = {}
    prefix = "src/openflight/camera/"
    saw_tree = worktree.returncode == 0 and worktree.stdout.strip() == "true"
    for record in listing.split(b"\\0"):
        if not record or b"\\t" not in record:
            continue
        meta, path_bytes = record.split(b"\\t", 1)
        path = path_bytes.decode()
        name = path.rsplit("/", 1)[-1]
        if not (path.startswith(prefix) and path.count("/") == 3 and name in required):
            continue
        _mode, _kind, blob = meta.decode().split(" ")
        data = subprocess.check_output(
            ["git", "--no-replace-objects", "-C", sys.argv[3], "cat-file", "blob", blob],
        )
        pins[name] = {"sha256": hashlib.sha256(data).hexdigest()}
    if saw_tree:
        missing = [name for name in required if name not in pins]
        if missing:
            raise SystemExit(
                "snapshot pins missing required camera modules: " + ", ".join(missing)
            )
        pins_path = Path(sys.argv[5]).resolve().parent / "snapshot_pins.json"
        pins_path.write_text(json.dumps(pins, sort_keys=True), encoding="utf-8")
replay.COMMIT = sys.argv[2]
replay.run(__import__("argparse").Namespace(
    checkout=isolated, split=Path(sys.argv[4]), out=Path(sys.argv[5]),
    stress_test=sys.argv[6] == "B", snapshot_pins=pins_path,
))
observed = sys.modules.get("openflight.camera.recording_observations")
if observed is not None:
    observed_path = Path(observed.__file__).resolve()
    if not observed_path.is_relative_to(source / "openflight"):
        raise SystemExit("openflight import escaped the verified snapshot")
"""


class HarnessIntegrityError(Exception):
    """The benchmark inputs failed a fail-closed integrity check."""


def _git_env():
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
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


def _object_format(checkout):
    try:
        return _git(checkout, "rev-parse", "--show-object-format").strip() or "sha1"
    except HarnessIntegrityError:
        return "sha1"


def _blob_id(data, object_format):
    header = f"blob {len(data)}\0".encode()
    digest = hashlib.sha256 if object_format == "sha256" else hashlib.sha1
    return digest(header + data).hexdigest()


def _git_bytes(checkout, *args, input_bytes=None):
    try:
        result = subprocess.run(
            ["git", "--no-replace-objects", "-C", str(checkout), *args],
            input=input_bytes,
            check=False,
            capture_output=True,
            env=_git_env(),
        )
    except OSError as error:
        raise HarnessIntegrityError("verified source archive failed") from error
    if result.returncode != 0:
        raise HarnessIntegrityError("verified source archive failed")
    return result.stdout


def _tree_entries(checkout, commit):
    payload = _git_bytes(checkout, "ls-tree", "-r", "-z", "--full-tree", commit)
    entries = []
    for record in payload.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        mode, kind, sha = meta.decode().split(" ")
        entries.append((mode, kind, sha, path.decode()))
    return entries


def _cat_blobs(checkout, shas):
    payload = "".join(f"{sha}\n" for sha in shas).encode()
    data = _git_bytes(checkout, "cat-file", "--batch", input_bytes=payload)
    blobs = {}
    offset = 0
    for sha in shas:
        line_end = data.index(b"\n", offset)
        header = data[offset:line_end].decode().split()
        offset = line_end + 1
        if header[0] != sha or header[1] != "blob":
            raise HarnessIntegrityError("verified source blob cannot be read")
        size = int(header[2])
        blob = data[offset : offset + size]
        offset += size + 1
        if len(blob) != size:
            raise HarnessIntegrityError("verified source blob cannot be read")
        blobs[sha] = blob
    return blobs


def _symlink_destination(path, target, tree_paths):
    if not target or "\n" in target or "\x00" in target or "\\" in target:
        raise HarnessIntegrityError("committed symlink target is invalid")
    if target.startswith("/") or (len(target) >= 2 and target[1] == ":"):
        raise HarnessIntegrityError("committed symlink target is absolute")
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
    if joined.startswith("..") or joined.startswith("/") or joined in {"", "."}:
        raise HarnessIntegrityError("committed symlink target escapes the snapshot")
    on_import_path = path == "src" or path.startswith("src/")
    if on_import_path and joined != "src" and not joined.startswith("src/"):
        raise HarnessIntegrityError("symlink on the import path escapes src")
    present = joined in tree_paths or any(item.startswith(joined + "/") for item in tree_paths)
    if on_import_path and not present:
        raise HarnessIntegrityError("committed symlink target is not in the commit")
    return joined


def export_verified_source(checkout, commit, dest):
    """Materialize ``commit`` from blob bytes and bind every path to that tree."""
    dest = Path(dest).resolve()
    dest.mkdir(mode=0o700)
    object_format = _object_format(checkout)
    entries = _tree_entries(checkout, commit)
    paths = [path for _, _, _, path in entries]
    if len(paths) != len(set(paths)):
        raise HarnessIntegrityError("verified source archive has a duplicate path")
    blobs = _cat_blobs(checkout, [sha for _, _, sha, _ in entries])
    records = []
    links = []
    tree_paths = set(paths)
    for mode, kind, sha, path in entries:
        if kind != "blob" or mode not in {"100644", "100755", "120000"}:
            raise HarnessIntegrityError("verified source member is not a regular file")
        data = blobs[sha]
        if _blob_id(data, object_format) != sha:
            raise HarnessIntegrityError("verified source blob does not match the tree")
        target = dest.joinpath(*Path(path).parts)
        if not target.resolve().is_relative_to(dest):
            raise HarnessIntegrityError("verified source path escapes the snapshot")
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == "120000":
            text = data.decode("utf-8")
            _symlink_destination(path, text, tree_paths)
            os.symlink(text, target)
            links.append(path)
        else:
            target.write_bytes(data)
            os.chmod(target, 0o755 if mode == "100755" else 0o644)
        records.append((path, mode, sha))
    found = set()
    for dirpath, dirnames, filenames in os.walk(dest, followlinks=False):
        base = Path(dirpath)
        for name in list(dirnames):
            entry = base / name
            if entry.is_symlink():
                found.add(entry.relative_to(dest).as_posix())
                dirnames.remove(name)
        for name in filenames:
            found.add((base / name).relative_to(dest).as_posix())
    if found != tree_paths:
        raise HarnessIntegrityError("verified snapshot does not match the commit tree")
    rows = [f"{mode} {sha} {path}" for path, mode, sha in sorted(records)]
    digest = hashlib.sha256(("\n".join(rows) + "\n").encode()).hexdigest()
    os.chmod(dest, 0o700)
    return {
        "path": dest,
        "snapshot_object_format": object_format,
        "snapshot_file_count": len(records),
        "snapshot_symlink_count": len(links),
        "snapshot_manifest_sha256": digest,
    }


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
        "snapshot_object_format": source["snapshot_object_format"],
        "snapshot_file_count": source["snapshot_file_count"],
        "snapshot_symlink_count": source["snapshot_symlink_count"],
        "snapshot_manifest_sha256": source["snapshot_manifest_sha256"],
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


def _run_snapshot_tool(script, script_args, isolated, cwd, env, **kwargs):
    """Run a package tool with the verified snapshot ahead of site-packages."""
    launcher = (
        "import runpy, sys\n"
        "from pathlib import Path\n"
        "snapshot_src = str(Path(sys.argv[1]).resolve())\n"
        "script = Path(sys.argv[2]).resolve()\n"
        "tools = str(script.parent)\n"
        "cwd = str(Path.cwd().resolve())\n"
        "sys.path[:] = [entry for entry in sys.path if entry not in {'', cwd}]\n"
        "sys.path.insert(0, tools)\n"
        "sys.path.insert(0, snapshot_src)\n"
        "sys.argv = [str(script), *sys.argv[3:]]\n"
        "runpy.run_path(str(script), run_name='__main__')\n"
    )
    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            launcher,
            str(isolated / "src"),
            str(script),
            *map(str, script_args),
        ],
        cwd=cwd,
        env=env,
        **kwargs,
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
        _run_snapshot_tool(
            tools / "validate_transfer.py",
            [split],
            isolated,
            cwd,
            env,
            check=True,
            stdout=stream,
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
            result = _run_snapshot_tool(
                tools / "score.py",
                [benchmark, run_path / "predictions.json"],
                isolated,
                cwd,
                env,
                stdout=stream,
                check=False,
            )
        score_status.append(result.returncode)
    with (output / "acceptance.json").open("wb") as stream:
        result = _run_snapshot_tool(
            tools / "compare_runs.py",
            [benchmark, *run_paths],
            isolated,
            cwd,
            env,
            stdout=stream,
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
    parser.add_argument(
        "--package-sha256",
        default=PACKAGE_SHA,
        help="expected transfer SHA-256; defaults to the pinned private package",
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
        handle, digest = open_verified_archive(args.archive, args.package_sha256, stage)
        output.mkdir(mode=0o700, parents=True, exist_ok=False)
        kept = output / "package-stage"
        kept.mkdir(mode=0o700)
        os.rename(stage / "transfer.zip", kept / "transfer.zip")
        snapshot = export_verified_source(checkout, head, output / "verified_src")
        extracted = output / "extracted_package"
        extracted.mkdir(mode=0o700)
        extract_archive(handle, extracted)
        config_identity = verify_pr63_config(extracted, args.frozen_config_sha256)
        cwd = output / "replay_cwd"
        cwd.mkdir(mode=0o700)
        runtime = probe_runtime(snapshot["path"], cwd)
        write_run_manifest(
            output,
            commit=head,
            package_digest=digest,
            config_identity=config_identity,
            source={
                "verified_commit": head,
                "verified_tree_sha": tree,
                "isolated_source_root": "verified_src",
                "source_snapshot_mode": "git-tree-blobs",
                "isolated_cwd": "replay_cwd",
                "snapshot_object_format": snapshot["snapshot_object_format"],
                "snapshot_file_count": snapshot["snapshot_file_count"],
                "snapshot_symlink_count": snapshot["snapshot_symlink_count"],
                "snapshot_manifest_sha256": snapshot["snapshot_manifest_sha256"],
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
