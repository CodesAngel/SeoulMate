"""What every request passes through: compression, database errors, limits, logging, response times.

The real backend/server.py setup around a few small routes; no models and no database.
"""

import json
import logging
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

import rate_limit
import server
from auth import AuthenticatedUser
from latency import LATENCY, LatencyWindow, percentile, summarize
from rate_limit import ACCOUNT_LIMITS, LIMITER, SEARCH, SUGGEST, Limit, RateLimiter, count_action, too_many, visitor
from request_log import JsonFormatter, setup_logging

SITE = "https://seoulmate.example"
VISITOR = ("203.0.113.9", 1)
SECRET_TEXT = "my private note"


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    """Time that only moves when a test says so, for the limits."""
    fake = Clock()
    monkeypatch.setattr(LIMITER, "clock", fake)
    return fake


@pytest.fixture
def app(monkeypatch):
    """An app with the real middleware. Limits and counts are put back afterwards: other tests expect them off."""
    monkeypatch.setattr(LIMITER, "enabled", False)
    monkeypatch.delenv("SEOULMATE_TRUSTED_KEY", raising=False)
    monkeypatch.delenv("SEOULMATE_RATE_LIMITS", raising=False)
    LIMITER.clear()
    LATENCY.clear()
    api = FastAPI()
    server.set_up_server(api, [SITE])

    @api.get("/recommend")
    def recommend(title: str = ""):
        return {"title": title}

    @api.get("/suggest")
    def suggest():
        return []

    @api.get("/community/posts/{post_id}")
    def post(post_id: str):
        return {"id": post_id}

    @api.get("/big")
    def big():
        return {"text": "Seoul " * 1000}

    @api.get("/slow-database")
    def slow_database():
        raise OperationalError(f"INSERT INTO notes VALUES ('{SECRET_TEXT}')", {"body": SECRET_TEXT}, Exception("canceled"))

    @api.get("/no-connection")
    def no_connection():
        raise PoolTimeoutError("QueuePool limit of size 5 overflow 5 reached")

    @api.get("/half-emoji")
    def half_emoji():
        "\ud83d".encode("utf-8")

    @api.get("/missing-row/{table}")
    def missing_row(table: str):
        error = Exception("violates foreign key constraint")
        error.sqlstate = "23503"
        error.diag = SimpleNamespace(message_detail=f'Key (user_id)=(1) is not present in table "{table}".')
        raise IntegrityError("INSERT", {}, error)

    @api.get("/broken")
    def broken():
        raise RuntimeError("a bug")

    yield api
    LIMITER.clear()
    LATENCY.clear()


@pytest.fixture
def client(app):
    return TestClient(app, client=VISITOR, raise_server_exceptions=False)


@pytest.fixture
def log_lines(app):
    """The log as the server writes it: call it to get the lines so far, as dictionaries."""
    lines = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))

    handler = Keep()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("seoulmate")
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    yield lambda: [json.loads(line) for line in lines]
    logger.removeHandler(handler)
    logger.setLevel(level)


# Compression and database errors


def test_big_answers_are_compressed_and_small_ones_are_not(client):
    big = client.get("/big", headers={"Accept-Encoding": "gzip"})
    assert big.headers["content-encoding"] == "gzip"
    assert int(big.headers["content-length"]) < 1000 < len(big.content)
    assert "Accept-Encoding" in big.headers["vary"]
    assert "content-encoding" not in client.get("/suggest", headers={"Accept-Encoding": "gzip"}).headers
    assert "content-encoding" not in client.get("/big", headers={"Accept-Encoding": "identity"}).headers


@pytest.mark.parametrize("path", ["/slow-database", "/no-connection"])
def test_a_database_that_does_not_answer_is_a_503_without_values_in_the_log(client, log_lines, path):
    answer = client.get(path, headers={"Origin": SITE})
    assert answer.status_code == 503
    assert "try again" in answer.json()["detail"]
    assert answer.headers["retry-after"] == "5"
    assert answer.headers["access-control-allow-origin"] == SITE
    errors = [line for line in log_lines() if line["msg"] == "database unavailable"]
    assert len(errors) == 1 and errors[0]["level"] == "error" and errors[0]["request_id"]
    assert SECRET_TEXT not in json.dumps(log_lines())


def test_half_an_emoji_is_a_422(client):
    assert client.get("/half-emoji").status_code == 422


def test_a_deleted_account_is_a_401_and_other_missing_rows_stay_errors(client):
    assert client.get("/missing-row/profiles").status_code == 401
    assert client.get("/missing-row/dramas").status_code == 500


def test_health_says_whether_the_database_answers(client, monkeypatch):
    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, _statement):
            if self.down:
                raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr(server.database, "SessionLocal", Session)
    Session.down = False
    assert client.get("/health").json()["status"] == "ok"
    Session.down = True
    assert client.get("/health").status_code == 503


# Limits


def test_the_window_slides(clock):
    limiter, limit = RateLimiter(clock), Limit(3, 10)
    assert [limiter.hit(("a",), limit) for _ in range(2)] == [0, 0]
    clock.now += 6
    assert limiter.hit(("a",), limit) == 0
    assert limiter.hit(("a",), limit) == 4  # until the first two are 10 seconds old
    assert limiter.hit(("b",), limit) == 0, "somebody else has their own count"
    clock.now += 3.5
    assert limiter.hit(("a",), limit) == 1, "never 0 while refusing"
    clock.now += 0.5
    # The refused ones didn't count, so two places are free and not more.
    assert [limiter.hit(("a",), limit) for _ in range(3)] == [0, 0, 6]


def test_memory_stays_bounded(clock, monkeypatch):
    monkeypatch.setattr(rate_limit, "MAX_KEYS", 10)
    limiter, limit = RateLimiter(clock), Limit(1, 10)
    for i in range(10):
        limiter.hit((i,), limit)
    clock.now += 1
    limiter.hit(("new",), limit)
    assert len(limiter._hits) == 10, "all are recent: only the first one makes room"
    assert limiter.hit((9,), limit) > 0 and limiter.hit(("new",), limit) > 0
    clock.now += 4000
    limiter.hit(("later",), limit)
    assert len(limiter._hits) == 1, "old ones go first"


def test_who_counts_as_one_visitor():
    assert visitor("203.0.113.9") == "203.0.113.9"
    assert visitor("::ffff:203.0.113.9") == "203.0.113.9"
    assert visitor("2001:db8:1:2:aaaa::1") == visitor("2001:db8:1:2:bbbb::2") != visitor("2001:db8:1:3::1")
    for unknown in ("127.0.0.1", "::1", "::ffff:127.0.0.1", "", None, "testclient"):
        assert visitor(unknown) is None, unknown


def test_a_refused_search_can_be_read_by_the_website(client, clock):
    for _ in range(SEARCH.count):
        assert client.get("/recommend").status_code == 200
    clock.now += 20
    refused = client.get("/recommend", headers={"Origin": SITE})
    assert refused.status_code == 429
    assert refused.json() == {"detail": "That was a lot at once. Please try again in 40 seconds."}
    assert refused.headers["retry-after"] == "40"
    assert refused.headers["access-control-allow-origin"] == SITE
    assert "Retry-After" in refused.headers["access-control-expose-headers"]
    assert client.get("/suggest").status_code == 200, "suggestions have their own limit"
    assert client.get("/community/posts/1").status_code == 200
    clock.now += 40
    assert client.get("/recommend").status_code == 200


def test_the_wait_reads_well():
    assert too_many(1).endswith("in 1 second.")
    assert too_many(89).endswith("in 89 seconds.")
    assert too_many(3000).endswith("in 50 minutes.")


def test_preflights_and_the_main_page_are_not_counted(client):
    ask = {"Origin": SITE, "Access-Control-Request-Method": "GET"}
    for _ in range(SEARCH.count + 5):
        assert client.options("/recommend", headers=ask).status_code == 200
        client.options("/recommend")
        client.get("/")
    assert not LIMITER._hits


def test_a_forwarded_address_is_not_believed(client):
    """uvicorn already put the real address in client; the header can hold anything a visitor wrote."""
    for i in range(SUGGEST.count):
        client.get("/suggest", headers={"X-Forwarded-For": f"198.51.100.{i}"})
    assert client.get("/suggest", headers={"X-Forwarded-For": "198.51.100.250"}).status_code == 429


def test_without_an_address_nobody_is_limited(app, log_lines):
    local = TestClient(app, client=("127.0.0.1", 1))
    for _ in range(SUGGEST.count + 5):
        assert local.get("/suggest").status_code == 200
    assert sum("X-Forwarded-For" in line["msg"] for line in log_lines()) == 1


def test_only_the_right_key_skips_the_visitor_limits(client, monkeypatch):
    for _ in range(SUGGEST.count):
        client.get("/suggest")
    # No key set on the server: nothing can match it, not even an empty header.
    for sent in ("", "anything"):
        assert client.get("/suggest", headers={"X-SeoulMate-Key": sent}).status_code == 429
    monkeypatch.setenv("SEOULMATE_TRUSTED_KEY", "right")
    for sent in ("", "wrong", "rightt"):
        assert client.get("/suggest", headers={"X-SeoulMate-Key": sent}).status_code == 429
    assert client.get("/suggest", headers={"X-SeoulMate-Key": "right"}).status_code == 200


def test_limits_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(LIMITER, "enabled", True)
    monkeypatch.setenv("SEOULMATE_RATE_LIMITS", "0")
    api = FastAPI()
    server.set_up_server(api, [SITE])
    off = TestClient(api, client=VISITOR)
    assert {off.get("/suggest").status_code for _ in range(SUGGEST.count + 5)} == {404}
    user = AuthenticatedUser(id=uuid.uuid4(), role="authenticated")
    for _ in range(ACCOUNT_LIMITS["post"].count + 1):
        count_action("post", user)


def test_actions_are_counted_per_account(app, clock):
    mina, juno = (AuthenticatedUser(id=uuid.uuid4(), role="authenticated") for _ in range(2))
    current = mina

    @app.post("/community/posts")
    def create(user: AuthenticatedUser = Depends(lambda: current)):
        count_action("post", user)
        return {}

    client = TestClient(app, client=VISITOR)
    most = ACCOUNT_LIMITS["post"].count
    assert [client.post("/community/posts").status_code for _ in range(most + 1)] == [200] * most + [429]
    clock.now += 600
    refused = client.post("/community/posts")
    assert refused.headers["retry-after"] == "3000"
    assert refused.json()["detail"].endswith("in 50 minutes.")
    count_action("comment", mina)  # each action has its own count
    current = juno
    assert client.post("/community/posts").status_code == 200, "same address, other account"


# Logging


def requests_in(lines):
    return [line for line in lines if line["logger"] == "seoulmate.request"]


def test_the_request_line_names_the_route_and_nothing_private(client, log_lines):
    answer = client.get(f"/community/posts/{SECRET_TEXT}?q=goblin", headers={"Authorization": "Bearer abc.def"})
    [line] = requests_in(log_lines())
    assert (line["method"], line["route"], line["status"]) == ("GET", "/community/posts/{post_id}", 200)
    assert line["ms"] >= 0
    assert line["request_id"] == answer.headers["x-request-id"]
    text = json.dumps(line)
    for private in (SECRET_TEXT, "private", "goblin", "abc.def", VISITOR[0]):
        assert private not in text


def test_a_request_id_can_be_sent_along(client):
    assert client.get("/suggest", headers={"X-Request-ID": "from-the-site-1"}).headers["x-request-id"] == "from-the-site-1"
    for bad in ("short", "x" * 65, 'has "quotes" in it'):
        made = client.get("/suggest", headers={"X-Request-ID": bad}).headers["x-request-id"]
        assert made != bad and len(made) == 16


def test_a_crash_is_logged_with_its_request(client, log_lines):
    assert client.get("/broken").status_code == 500
    crash, line = log_lines()
    assert "a bug" in crash["error"] and crash["request_id"] == line["request_id"]
    assert (line["route"], line["status"], line["level"]) == ("/broken", 500, "warning")


def test_unknown_paths_and_methods_are_not_kept(client, log_lines):
    client.get("/wp-admin/setup.php")
    client.request("INVENTED", "/suggest")
    lines = requests_in(log_lines())
    assert [(line["method"], line["route"]) for line in lines] == [("GET", "(no route)"), ("OTHER", "/suggest")]


def test_a_refused_request_is_logged_as_limited(client, clock, log_lines):
    for _ in range(SUGGEST.count + 1):
        client.get("/suggest")
    *_, refused = requests_in(log_lines())
    assert (refused["route"], refused["limit"], refused["status"]) == ("(limited)", "suggest", 429)


def test_a_log_line_is_one_line_of_json():
    record = logging.makeLogRecord({"name": "x", "levelname": "INFO", "msg": "two\nlines %s", "args": ("도깨비",)})
    record.color_message = "\x1b[1mthe same\x1b[0m"
    line = JsonFormatter().format(record)
    assert "\n" not in line and "도깨비" in line
    assert set(json.loads(line)) == {"ts", "level", "logger", "msg"}


def test_the_real_setup_is_quiet_about_searches(monkeypatch, capsys):
    root = logging.getLogger()
    names = ("", "seoulmate", "httpx", "sentence_transformers", "uvicorn", "uvicorn.error", "uvicorn.access")
    before = [(logging.getLogger(n), logging.getLogger(n).level, logging.getLogger(n).disabled) for n in names]
    handlers = root.handlers[:]
    monkeypatch.delenv("SEOULMATE_LOG_LEVEL", raising=False)
    monkeypatch.delenv("SEOULMATE_LOG_FORMAT", raising=False)
    try:
        setup_logging()
        logging.getLogger("seoulmate.app").debug("Expanded Query: goblin")
        logging.getLogger("uvicorn.access").info("GET /recommend?title=goblin")
        logging.getLogger("uvicorn.error").info("Application startup complete.")
        [line] = capsys.readouterr().err.splitlines()
        assert json.loads(line)["msg"] == "Application startup complete."
        # sentence-transformers draws a progress bar per search when its logger is at INFO.
        assert logging.getLogger("sentence_transformers").getEffectiveLevel() == logging.WARNING
        monkeypatch.setenv("SEOULMATE_LOG_LEVEL", "debug")
        setup_logging()
        assert logging.getLogger("seoulmate.app").isEnabledFor(logging.DEBUG)
    finally:
        root.handlers[:] = handlers
        for logger, level, disabled in before:
            logger.setLevel(level)
            logger.disabled = disabled


# Response times


def test_percentiles_are_times_that_a_request_had():
    values = [float(n) for n in range(100, 0, -1)]
    assert [percentile(values, p) for p in (50, 95, 99)] == [50, 95, 99]
    assert percentile([7.0], 95) == 7
    assert percentile([1.0, 900.0], 95) == 900


def test_refused_requests_do_not_make_a_route_look_fast():
    numbers = summarize([(100.0, 200)] * 10 + [(300.0, 503)] * 10 + [(0.1, 429)] * 1000)
    assert (numbers["count"], numbers["p50_ms"], numbers["p95_ms"]) == (20, 100, 300)
    assert (numbers["errors"], numbers["limited"]) == (10, 1000)
    only_refused = summarize([(0.1, 429)])
    assert (only_refused["count"], only_refused["p95_ms"], only_refused["max_ms"]) == (0, None, None)


def test_the_window_forgets(clock):
    window = LatencyWindow(window=60, clock=clock)
    window.add("GET /old", 5, 200)
    window.add("GET /a", 1000, 200)
    clock.now += 40
    window.add("GET /a", 10, 200)
    window.add("GET /a", 20, 200)
    assert list(window.summary()) == ["GET /a", "GET /old"], "busiest first"
    clock.now += 30
    assert list(window.summary()) == ["GET /a"]
    assert window.summary()["GET /a"]["max_ms"] == 20


def test_response_times_need_the_key(client, app, monkeypatch):
    assert client.get("/ops/latency").status_code == 404
    monkeypatch.setenv("SEOULMATE_TRUSTED_KEY", "right")
    assert client.get("/ops/latency", headers={"X-SeoulMate-Key": "wrong"}).json() == {"detail": "Not Found"}
    for _ in range(SUGGEST.count + 3):
        client.get("/suggest")
    client.options("/suggest")
    key = {"X-SeoulMate-Key": "right"}
    found = client.get("/ops/latency", headers=key).json()
    assert found["routes"]["GET /suggest"]["count"] == SUGGEST.count
    assert found["routes"]["GET /suggest"]["limited"] == 0
    assert found["routes"]["(limited) suggest"]["limited"] == 3
    assert not any("OPTIONS" in route for route in found["routes"])
    assert found["visitor_limits"] is True
    local = TestClient(app, client=("127.0.0.1", 1))
    assert local.get("/ops/latency", headers=key).json()["visitor_limits"] is False
    assert "/ops/latency" not in client.get("/openapi.json").json()["paths"]
