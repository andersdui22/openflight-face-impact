"""Run independent, fail-closed acceptance with a locally supplied transfer ZIP."""

import argparse
from hashlib import file_digest
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


PACKAGE_SHA = "6b98b97b6a5b8d9e03a03ded1b7faa35036196251780aa2fe2f1a2b88796b223"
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--commit", required=True, help="exact clean source commit to evaluate")
    parser.add_argument("--out", type=Path, required=True, help="new private output directory")
    parser.add_argument("--split", choices=("A", "B"), default="A")
    parser.add_argument("--stress-test", action="store_true", help="run B only after freezing A changes")
    args = parser.parse_args()
    if args.split == "B" and not args.stress_test:
        parser.error("B requires --stress-test")
    with args.archive.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != PACKAGE_SHA:
            parser.error("transfer ZIP SHA-256 mismatch")
    output = args.out.resolve()
    checkout = args.checkout.resolve()
    git_root = Path(__file__).resolve().parents[1]
    if any(output.is_relative_to(root) for root in (checkout, git_root)):
        parser.error("keep outputs outside the repository and checkout")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    env = {**os.environ, "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1",
           "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}

    with TemporaryDirectory() as directory:
        root = Path(directory)
        with ZipFile(args.archive) as archive:
            if archive.testzip() is not None:
                parser.error("transfer ZIP CRC mismatch")
            archive.extractall(root)
        tools = root / "tools"
        split = root / ("A_DEVELOPMENT" if args.split == "A" else "B_STRESS_DO_NOT_TUNE")
        benchmark = split / "benchmark_v1.1.zip"
        run_paths = [output / f"run_{number}" for number in range(1, 4)]
        with (output / "integrity.json").open("wb") as stream:
            subprocess.run([sys.executable, tools / "validate_transfer.py", split],
                           check=True, stdout=stream, env=env)
        score_status = []
        for run_path in run_paths:
            subprocess.run([sys.executable, "-c", REPLAY, tools, args.commit, checkout,
                            split, run_path, args.split], check=True, env=env)
            with (run_path / "score.json").open("wb") as stream:
                result = subprocess.run([sys.executable, tools / "score.py", benchmark,
                                         run_path / "predictions.json"], stdout=stream, env=env, check=False)
            score_status.append(result.returncode)
        with (output / "acceptance.json").open("wb") as stream:
            result = subprocess.run([sys.executable, tools / "compare_runs.py", benchmark, *run_paths],
                                    stdout=stream, env=env, check=False)
        return 0 if result.returncode == 0 and not any(score_status) else 1


if __name__ == "__main__":
    sys.exit(main())
