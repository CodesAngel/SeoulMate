"""scripts/latency_report.py and scripts/check_api.py, against a made-up log and a small local server."""

import io
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_api
import latency_report


def line(route, ms, status=200, method="GET", **more):
    return json.dumps({
        "logger": "seoulmate.request", "msg": "request", "method": method, "route": route,
        "status": status, "ms": ms, **more,
    })


LOG = "\n".join([
    "Loading weights: 100%|##########| 199/199",
    "Traceback (most recent call last):",
    "[1, 2]",
    '"text"',
    json.dumps({"logger": "seoulmate.app", "msg": "Loaded 2160 dramas"}),
    json.dumps({"logger": "seoulmate.request", "msg": "request", "method": "GET", "route": "/x"}),
    *[line("/recommend", ms) for ms in range(100, 2100, 100)],
    line("/recommend", 3000, status=503),
    line("/profile/{user_id}", 9000),
    line("/recommend", 1, method="OPTIONS"),
    *[line("(limited)", 0.2, status=429, limit="search")] * 4,
])


def report(monkeypatch, capsys, *args, log=LOG):
    monkeypatch.setattr(sys, "stdin", io.StringIO(log))
    code = latency_report.main(list(args))
    return code, capsys.readouterr().out


def test_the_report_has_a_row_per_route(monkeypatch, capsys):
    code, out = report(monkeypatch, capsys)
    rows = [row.split("  ") for row in out.splitlines()]
    cells = [[cell.strip() for cell in row if cell.strip()] for row in rows]
    assert code == 0
    assert cells == [
        ["route", "requests", "P50 ms", "P95 ms", "P99 ms", "max ms", "errors", "429s"],
        ["GET /recommend", "21", "1100", "2000", "3000", "3000", "1", "0"],
        ["GET /profile/{user_id}", "1", "9000", "9000", "9000", "9000", "0", "0"],
        ["(limited) search", "0", "-", "-", "-", "-", "0", "4"],
    ]


def test_the_report_can_fail_on_a_slow_route(monkeypatch, capsys):
    assert report(monkeypatch, capsys, "--max-p95", "2000")[0] == 0, "one slow profile request is not enough"
    code, out = report(monkeypatch, capsys, "--max-p95", "1999")
    assert code == 1 and "Too slow: GET /recommend" in out and "Too slow: GET /profile" not in out
    assert report(monkeypatch, capsys, "--max-p95", "1999", "--min-count", "22")[0] == 0
    code, out = report(monkeypatch, capsys, "--max-p95", "5000", "--min-count", "1", "--route", "/profile")
    assert code == 1 and "/recommend" not in out


def test_the_report_reads_a_file_and_an_empty_log(tmp_path, monkeypatch, capsys):
    saved = tmp_path / "api.log"
    saved.write_text(LOG, encoding="utf-8")
    assert latency_report.main([str(saved)]) == 0
    assert "GET /recommend" in capsys.readouterr().out
    assert report(monkeypatch, capsys, log="nothing here") == (0, "No request lines found.\n")


KEY = "a-secret-key"
GOOD = {"count": 100, "p50_ms": 90.0, "p95_ms": 400.0, "p99_ms": 500.0, "max_ms": 600.0, "errors": 5, "limited": 0}


@pytest.fixture
def api(monkeypatch):
    """A local server: answers[path] is a list of (status, body), of which the last one repeats."""
    answers, asked = {}, []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.path, self.headers.get("X-SeoulMate-Key")))
            waiting = answers.get(self.path, [(404, {})])
            status, body = waiting.pop(0) if len(waiting) > 1 else waiting[0]
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *_):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    monkeypatch.setattr(check_api, "API_URL", f"http://127.0.0.1:{http.server_port}")
    monkeypatch.setattr(check_api, "WAIT_SECONDS", 0)
    monkeypatch.setenv("SEOULMATE_TRUSTED_KEY", KEY)
    answers["/health"] = [(200, {"status": "ok"})]
    answers["asked"] = asked
    yield answers
    http.shutdown()
    http.server_close()


def times(**routes):
    return [(200, {"visitor_limits": True, "routes": {f"GET /{name}": numbers for name, numbers in routes.items()}})]


def test_a_healthy_api_passes_and_the_key_stays_out_of_the_output(api, capsys):
    api["/ops/latency"] = times(recommend=GOOD)
    assert check_api.main() == 0
    out = capsys.readouterr().out
    assert "::" not in out and "P95 400.0 ms" in out
    assert KEY not in out
    assert api["asked"] == [("/health", None), ("/ops/latency", KEY)]


def test_one_bad_answer_is_tried_again_and_three_mean_down(api, capsys):
    api["/ops/latency"] = times()
    api["/health"] = [(503, {}), (503, {}), (200, {})]
    assert check_api.main() == 0
    api["/health"] = [(503, {})]
    assert check_api.main() == 1
    assert "::error::The API is down" in capsys.readouterr().out


def test_no_answer_at_all_is_down(monkeypatch, api, capsys):
    monkeypatch.setattr(check_api, "API_URL", "http://127.0.0.1:1")
    assert check_api.main() == 1
    assert "no answer" in capsys.readouterr().out


@pytest.mark.parametrize("change, fails", [
    ({"p95_ms": 2000.0}, False),
    ({"p95_ms": 2001.0}, True),
    ({"errors": 6}, True),
    ({"p95_ms": 9000.0, "errors": 19, "count": 19}, False),
    ({"p95_ms": None, "count": 0, "errors": 0, "limited": 500}, False),
])
def test_slow_or_failing_routes_fail_the_check(api, capsys, change, fails):
    api["/ops/latency"] = times(recommend={**GOOD, **change}, suggest=GOOD)
    assert check_api.main() == int(fails)
    assert ("::error::GET /recommend" in capsys.readouterr().out) == fails


def test_not_set_up_yet_is_a_notice_and_not_a_failure(monkeypatch, api, capsys):
    api["/health"] = [(404, {})]
    api["/"] = [(200, {})]
    assert check_api.main() == 0  # an API from before both pages
    assert capsys.readouterr().out.count("::notice::") == 2
    monkeypatch.delenv("SEOULMATE_TRUSTED_KEY")
    assert check_api.main() == 0
    assert "SEOULMATE_TRUSTED_KEY secret is not set" in capsys.readouterr().out
    api["/"] = [(502, {})]
    assert check_api.main() == 1


def test_limits_that_are_off_are_a_warning(api, capsys):
    api["/ops/latency"] = [(200, {"visitor_limits": False, "routes": {}})]
    assert check_api.main() == 0
    assert "::warning::Visitor limits are off" in capsys.readouterr().out
