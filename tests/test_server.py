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
