"""Response times per route: percentiles over the last hour, kept in memory."""

import math
import threading
import time
from collections import defaultdict, deque

WINDOW_SECONDS = 3600
MAX_SAMPLES_PER_ROUTE = 5000


def percentile(values: list[float], percent: float) -> float:
    """Nearest-rank percentile: a time that a real request had, not an average of two."""
    ordered = sorted(values)
    rank = max(1, math.ceil(percent / 100 * len(ordered)))
    return ordered[rank - 1]


def route_key(entry: dict) -> str:
    """The name to count a request line by: "GET /recommend", or "(limited) search" when it was refused."""
    if entry.get("limit"):
        return f"(limited) {entry['limit']}"
    return f"{entry['method']} {entry['route']}"


def summarize(samples: list[tuple[float, int]]) -> dict:
    """Counts and percentiles for (milliseconds, status) pairs.

    Refused requests (429) are only in "limited": they take no time and would make a route look fast.
    """
    times = [ms for ms, status in samples if status != 429]
    return {
        "count": len(times),
        "p50_ms": percentile(times, 50) if times else None,
        "p95_ms": percentile(times, 95) if times else None,
        "p99_ms": percentile(times, 99) if times else None,
        "max_ms": max(times, default=None),
        "errors": sum(status >= 500 for _, status in samples),
        "limited": sum(status == 429 for _, status in samples),
    }


class LatencyWindow:
    def __init__(self, window: float = WINDOW_SECONDS, clock=time.monotonic):
        self.window = window
        self.clock = clock
        self._samples = defaultdict(lambda: deque(maxlen=MAX_SAMPLES_PER_ROUTE))
        self._lock = threading.Lock()

    def add(self, route: str, ms: float, status: int) -> None:
        with self._lock:
            self._samples[route].append((self.clock(), ms, status))

    def summary(self) -> dict[str, dict]:
        """{route: numbers}, busiest route first. Routes with no request in the window are left out."""
        oldest = self.clock() - self.window
        with self._lock:
            recent = {
                route: [(ms, status) for at, ms, status in samples if at >= oldest]
                for route, samples in self._samples.items()
            }
        found = {route: summarize(samples) for route, samples in recent.items() if samples}
        return dict(sorted(found.items(), key=lambda item: -item[1]["count"]))

    def clear(self) -> None:
        with self._lock:
            self._samples.clear()


LATENCY = LatencyWindow()
