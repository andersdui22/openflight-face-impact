"""Small rolling workload measurements selected by the live observer."""

from collections import deque


def _summary(samples):
    ordered = sorted(samples.copy())
    count = len(ordered)
    return {
        "samples": count,
        "mean_ns": round(sum(ordered) / count) if count else None,
        "p95_ns": ordered[(95 * count - 1) // 100] if count else None,
        "max_ns": ordered[-1] if count else None,
    }


class LiveProcessingDiagnostics:
    """Track recent CPU-side elapsed work without adding camera waits or images."""

    def __init__(self):
        self.detector = deque(maxlen=256)
        self.analysis_and_save = deque(maxlen=64)
        self.detector_queue_peak = 0

    def snapshot(self):
        """Monotonic process-clock values, not camera timestamps or guarantees."""
        return {
            "clock": "process_monotonic_wall",
            "detector_queue_peak": self.detector_queue_peak,
            "detector": _summary(self.detector),
            "analysis_and_save": _summary(self.analysis_and_save),
        }
