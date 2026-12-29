"""Is the live API up, and are its answers fast enough? Exits with 1 when not.

Run every hour by .github/workflows/api-monitor.yml. Only the standard library, so the job installs nothing.
The response times need SEOULMATE_TRUSTED_KEY; without it only /health is checked.
"""

import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request

API_URL = "https://seoulmate.indiasouthcentral.cloudapp.azure.com"
MAX_P95_MS = 2000
MAX_ERROR_SHARE = 0.05
MIN_REQUESTS = 20  # with fewer, P95 is just the slowest request
# Together longer than a normal restart, which takes one to two minutes.
TRIES = 4
WAIT_SECONDS = 45


def fetch(path: str, key: str = "") -> tuple[int, dict]:
    """(HTTP status, JSON body). Status 0 means no answer at all."""
    request = urllib.request.Request(API_URL + path, headers={"X-SeoulMate-Key": key} if key else {})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            status, body = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, body = error.code, b""
    except (OSError, http.client.HTTPException) as error:
        print(f"{path}: no answer ({error})")
        return 0, {}
    try:
        found = json.loads(body)
    except ValueError:
        found = {}
    return status, found if isinstance(found, dict) else {}


def fetch_with_tries(path: str, key: str = "", done: tuple[int, ...] = (200,)) -> tuple[int, dict]:
    for attempt in range(1, TRIES + 1):
        status, body = fetch(path, key)
        print(f"{path}, attempt {attempt}: HTTP {status}")
        if status in done:
            break
        if attempt < TRIES:
            time.sleep(WAIT_SECONDS)
    return status, body


def find_problems(routes: dict[str, dict]) -> list[str]:
    problems = []
    for route, numbers in routes.items():
        count = numbers["count"]
        if count < MIN_REQUESTS:
            continue
        if numbers["p95_ms"] > MAX_P95_MS:
            problems.append(f"{route}: P95 is {numbers['p95_ms']:.0f} ms over {count} requests (limit {MAX_P95_MS} ms)")
        if numbers["errors"] / count > MAX_ERROR_SHARE:
            problems.append(f"{route}: {numbers['errors']} of {count} requests failed with a server error")
    return problems


def main() -> int:
    status, _ = fetch_with_tries("/health", done=(200, 404))
    if status == 404:
        # A version from before /health: the main page still says whether it runs.
        print("::notice::/health is not live yet; checking the main page instead.")
        status, _ = fetch_with_tries("/")
    if status != 200:
        print(f"::error::The API is down: HTTP {status} after {TRIES} tries.")
        return 1

    key = os.environ.get("SEOULMATE_TRUSTED_KEY", "").strip()
    if not key:
        print("::notice::The SEOULMATE_TRUSTED_KEY secret is not set, so response times are not checked.")
        return 0
    status, latency = fetch_with_tries("/ops/latency", key, done=(200, 404))
    if status == 404:
        print("::notice::/ops/latency answered 404: not live yet, or the key here is not the one on the server.")
        return 0
    if status != 200 or "routes" not in latency:
        print(f"::error::/ops/latency did not answer properly (HTTP {status}).")
        return 1

    if latency.get("visitor_limits") is False:
        print("::warning::Visitor limits are off: switched off, or Nginx does not pass on the visitor's address.")
    for route, numbers in latency["routes"].items():
        print(
            f"{route}: {numbers['count']} requests, P50 {numbers['p50_ms']} ms, P95 {numbers['p95_ms']} ms, "
            f"{numbers['errors']} errors, {numbers['limited']} refused"
        )
    problems = find_problems(latency["routes"])
    for problem in problems:
        print(f"::error::{problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
