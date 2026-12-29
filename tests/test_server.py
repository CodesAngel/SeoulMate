"""What every request passes through: compression, database errors, limits, logging, response times.

The real backend/server.py setup around a few small routes; no models and no database.
"""

import json
import logging
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

import rate_limit
import server
from auth import AuthenticatedUser
from latency import LATENCY, LatencyWindow, percentile, summarize
from rate_limit import LIMITER, SEARCH, SUGGEST, Limit, RateLimiter, count_action, too_many, visitor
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
    for _ in range(10):
        count_action("post", user)


def test_actions_are_counted_per_account(app, clock):
    mina, juno = (AuthenticatedUser(id=uuid.uuid4(), role="authenticated") for _ in range(2))
    current = mina

    @app.post("/community/posts")
    def create(user: AuthenticatedUser = Depends(lambda: current)):
        count_action("post", user)
        return {}

    client = TestClient(app, client=VISITOR)
    assert [client.post("/community/posts").status_code for _ in range(6)] == [200] * 5 + [429]
    clock.now += 600
    refused = client.post("/community/posts")
    assert refused.headers["retry-after"] == "3000"
    assert refused.json()["detail"].endswith("in 50 minutes.")
    count_action("comment", mina)  # each action has its own count
    current = juno
    assert client.post("/community/posts").status_code == 200, "same address, other account"
