"""Score offline tracking against explicitly annotated frame observations.

Run with uv run --extra camera python -m openflight.camera.marker_tracking_benchmark
followed by benchmark JSON and an exported analysis JSON.
"""
import argparse
from itertools import permutations
import json
from math import dist
from pathlib import Path


def _matches(expected, observed, tolerance):
    # Each observation can explain at most one annotation.
    best = []
    cost = float("inf")
    for ordering in permutations(range(max(len(expected), len(observed)))):
        pairs = [(i, j, dist(point["position_px"], observed[j]["position_px"]))
                 for i, (point, j) in enumerate(zip(expected, ordering)) if j < len(observed)]
        valid = [(i, j, error) for i, j, error in pairs if error <= tolerance]
        total = sum(error for _, _, error in valid)
        if len(valid) > len(best) or (len(valid) == len(best) and total < cost):
            best, cost = valid, total
    return best


def score(benchmark, analysis):
    """Report annotated-frame metrics without making unlabelled frames negatives."""
    if (benchmark.get("schema_version") != 1
            or benchmark.get("evidence_class") not in {"synthetic", "independent_qa"}
            or benchmark.get("recording_id") != analysis.get("recording_id")):
        raise ValueError("benchmark must identify the matching recording and evidence class")
    frames = {frame["index"]: frame for frame in analysis["frames"]}
    annotated = benchmark["frames"]
    if not annotated or len({frame["index"] for frame in annotated}) != len(annotated):
        raise ValueError("benchmark requires unique annotated frames")
    metrics = {str(radius): {"true_positive": 0, "false_positive": 0, "missed": 0}
               for radius in (1, 2, 3)}
    switches = reacquired = duplicates = abstentions = identity_comparisons = identity_matches = 0
    expected_events = dict.fromkeys(("reacquisition", "duplicate", "abstention"), 0)
    identities = {}
    for truth in sorted(annotated, key=lambda frame: frame["index"]):
        if truth["index"] not in frames:
            raise ValueError("benchmark frame is absent from analysis")
        tracking = frames[truth["index"]]["marker_tracking"]
        observed = [track for track in tracking["tracks"] if track["observed"]]
        expected = truth["markers"]
        if len(expected) > 4 or len(observed) > 4:
            raise ValueError("benchmark supports up to four markers per frame")
        for radius, totals in metrics.items():
            pairs = _matches(expected, observed, int(radius))
            totals["true_positive"] += len(pairs)
            totals["false_positive"] += len(observed) - len(pairs)
            totals["missed"] += len(expected) - len(pairs)
        for i, j, _ in pairs:
            identity = expected[i].get("verified_id")
            if identity is not None:
                actual = observed[j]["id"]
                switches += identity in identities and identities[identity] != actual
                identities[identity] = actual
                identity_comparisons += 1
                identity_matches += identity == actual
        event = truth.get("expect")
        if event is not None:
            expected_events[event] += 1
        duplicates += event == "duplicate" and tracking["status"] == "duplicate" and not observed
        abstentions += event == "abstention" and not observed
        reacquired += event == "reacquisition" and tracking["status"] == "reacquired" and bool(observed)
    for totals in metrics.values():
        hits = totals["true_positive"]
        found, expected = hits + totals["false_positive"], hits + totals["missed"]
        totals["precision"] = hits / found if found else None
        totals["recall"] = hits / expected if expected else None
    departure = analysis.get("departure_candidate_index")
    interval = benchmark.get("departure_candidate_interval")
    return {
        "evidence_class": benchmark["evidence_class"], "annotated_frames": len(annotated),
        "algorithm_version": analysis.get("marker_tracking", {}).get("version"),
        "centroid_tolerances_px": metrics, "identity_switches": switches,
        "verified_identity_comparisons": identity_comparisons, "verified_identity_matches": identity_matches,
        "reacquisition_correct": reacquired, "duplicate_correct": duplicates, "abstention_correct": abstentions,
        "expected_events": expected_events, "departure_candidate_index": departure,
        "departure_in_expected_interval": (
            departure is not None and interval[0] <= departure <= interval[1] if interval else None
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", type=Path)
    parser.add_argument("analysis", type=Path)
    args = parser.parse_args()
    print(json.dumps(score(json.loads(args.benchmark.read_text(encoding="utf-8")),
                           json.loads(args.analysis.read_text(encoding="utf-8"))), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
