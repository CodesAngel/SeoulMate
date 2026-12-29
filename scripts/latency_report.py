"""Response times per route from the API's log, for any period.

On the server:
    journalctl -u seoulmate-api -o cat --since "1 day ago" | python scripts/latency_report.py

Give a file name instead of piping to read a saved log. Lines that are not request lines are skipped.
With --max-p95 it exits with 1 when a route is slower than that.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from latency import route_key, summarize  # noqa: E402

COLUMNS = ("count", "p50_ms", "p95_ms", "p99_ms", "max_ms", "errors", "limited")
HEADINGS = ("requests", "P50 ms", "P95 ms", "P99 ms", "max ms", "errors", "429s")


def read_samples(lines) -> dict[str, list[tuple[float, int]]]:
    """{route: [(milliseconds, status), ...]} from the log's request lines."""
    samples = defaultdict(list)
    for line in lines:
        try:
            entry = json.loads(line)
            if entry["logger"] != "seoulmate.request" or entry["method"] == "OPTIONS":
                continue
            sample = (float(entry["ms"]), int(entry["status"]))
            samples[route_key(entry)].append(sample)
        except (ValueError, KeyError, TypeError):
            continue  # progress bars, tracebacks and lines from before the log was JSON
    return samples


def table(routes: dict[str, dict]) -> str:
    rows = [("route", *HEADINGS)]
    for route, numbers in routes.items():
        cells = [numbers[column] for column in COLUMNS]
        rows.append((route, *("-" if cell is None else f"{cell:.0f}" for cell in cells)))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return "\n".join(
        "  ".join(cell.rjust(width) if i else cell.ljust(width) for i, (cell, width) in enumerate(zip(row, widths)))
        for row in rows
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Response times per route from the API's log.")
    parser.add_argument("file", nargs="?", help="a saved log; without it the log is read from standard input")
    parser.add_argument("--route", help='only routes that contain this text, such as "/recommend"')
    parser.add_argument("--max-p95", type=float, metavar="MS", help="exit with 1 when a route's P95 is above this")
    parser.add_argument(
        "--min-count", type=int, default=20,
        help="routes with fewer requests don't count for --max-p95 (default: %(default)s)",
    )
    args = parser.parse_args(argv)

    if args.file:
        with open(args.file, encoding="utf-8", errors="replace") as lines:
            samples = read_samples(lines)
    else:
        samples = read_samples(sys.stdin)
    routes = {
        route: summarize(found) for route, found in samples.items() if not args.route or args.route in route
    }
    if not routes:
        print("No request lines found.")
        return 0
    print(table(dict(sorted(routes.items(), key=lambda item: -item[1]["count"]))))

    slow = [
        route for route, numbers in routes.items()
        if args.max_p95 is not None and numbers["count"] >= args.min_count and numbers["p95_ms"] > args.max_p95
    ]
    for route in slow:
        print(f"Too slow: {route} has a P95 of {routes[route]['p95_ms']:.0f} ms (limit {args.max_p95:.0f} ms)")
    return 1 if slow else 0


if __name__ == "__main__":
    raise SystemExit(main())
