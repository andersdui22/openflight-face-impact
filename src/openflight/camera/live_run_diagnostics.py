"""Bounded candidate decisions for the current automatic training run."""

from collections import deque
from threading import Lock


class LiveRunDiagnostics:
    """Keep recent decision metadata, not media, coordinates or player data."""

    def __init__(self):
        self._recent = deque(maxlen=32)
        self._count = 0
        self._lock = Lock()

    def record(self, reason, bracket, index):
        with self._lock:
            self._recent.append((reason, *bracket, index))
            self._count += 1

    def snapshot(self):
        with self._lock:
            events, count = tuple(self._recent), self._count
        return {
            "candidate_events_total": count,
            "earlier_events_omitted": count - len(events),
            "recent_candidate_events": [
                {"reason": reason, "departure_bracket_indexes": [before, after], "decision_frame_index": index}
                for reason, before, after, index in events
            ],
        }
