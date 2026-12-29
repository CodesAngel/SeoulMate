"""Limits, compression and health against a real PostgreSQL that is slow, locked, full or gone."""

import socket
import time

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import text

from database import session as database

BUSY = {"detail": "The server is busy right now. Please try again in a moment."}


@pytest.fixture
def new_engine(api, monkeypatch):
    """Rebuild the API's engine with other settings, the way the API builds it; put the old one back after."""
    before = database.engine

    def build(url=None, **changes):
        for name, value in changes.items():
            monkeypatch.setattr(database, name, value)
        if database.engine is not before:
            database.engine.dispose()
        url = url or api.database_url
        database.use_api_timeouts(url.replace("postgresql://", "postgresql+psycopg://", 1))
        return database.engine

    yield build
    if database.engine is not before:
        database.engine.dispose()
    database.engine = before
    database.SessionLocal.configure(bind=before)


def short_limits(**limits) -> dict[str, str]:
    """The API's limits, some of them shorter so a test doesn't wait for seconds."""
    return {**database.API_SESSION_LIMITS, **limits}


def one_connection() -> dict:
    return {**database.POOL, "pool_size": 1, "max_overflow": 0}


def is_busy(answer) -> bool:
    return answer.status_code == 503 and answer.json() == BUSY and int(answer.headers["retry-after"]) > 0


def test_every_api_connection_has_the_limits_also_after_an_error(new_engine):
    engine = new_engine(POOL=one_connection())
    for _ in range(2):
        with engine.connect() as connection:
            for name, value in database.API_SESSION_LIMITS.items():
                assert connection.scalar(text(f"SHOW {name}")) == value
            with pytest.raises(Exception, match="division by zero"):
                connection.execute(text("SELECT 1 / 0"))


def test_a_query_that_is_too_slow_is_cut_off_and_gives_503(api, new_engine):
    new_engine(API_SESSION_LIMITS=short_limits(statement_timeout="500ms"))

    @api.client.app.get("/test/slow-query")
    def slow_query():
        with database.SessionLocal() as session:
            session.execute(text("SELECT pg_sleep(20)"))

    started = time.monotonic()
    answer = api.client.get("/test/slow-query")
    assert is_busy(answer), answer.text
    assert 0.5 <= time.monotonic() - started < 3
    assert api.client.get("/health").status_code == 200


def test_waiting_too_long_for_a_locked_row_gives_503_and_saves_nothing(api, new_engine):
    new_engine(API_SESSION_LIMITS=short_limits(lock_timeout="300ms"))
    user = api.new_user("Mina")
    rename = {"url": "/me/profile", "json": {"display_name": "New name"}, "headers": api.auth(user)}
    with psycopg.connect(api.database_url) as other:
        other.execute("SELECT 1 FROM profiles WHERE id = %s FOR UPDATE", (user,))
        started = time.monotonic()
        assert is_busy(api.client.patch(**rename))
        assert 0.3 <= time.monotonic() - started < 3
    assert api.sql("SELECT display_name FROM profiles WHERE id = %s", (user,)) == [("Mina",)]
    assert api.client.patch(**rename).status_code == 200


def test_no_free_connection_gives_503_until_one_comes_back(api, new_engine):
    engine = new_engine(POOL=one_connection(), API_POOL_WAIT_SECONDS=0.3)
    with engine.connect():
        assert is_busy(api.client.get("/community/posts"))
    assert api.client.get("/community/posts").status_code == 200


def test_a_script_can_take_long_on_a_connection_the_api_used_before(new_engine):
    engine = new_engine(POOL=one_connection(), API_SESSION_LIMITS=short_limits(statement_timeout="200ms"))
    with engine.begin() as connection:
        connection.execute(text(database.SCRIPT_LIMITS_SQL))
        assert connection.scalar(text("SHOW statement_timeout")) == "15min"
        assert connection.scalar(text("SHOW lock_timeout")) == "1min"
        connection.execute(text("SELECT pg_sleep(0.4)"))
    with engine.connect() as connection:  # the same one: the API's limits are back
        assert connection.scalar(text("SHOW statement_timeout")) == "200ms"


def test_a_big_answer_is_compressed_and_a_small_one_is_not(api):
    user = api.new_user()
    post = {"post_type": "discussion", "title": "Long", "body": "A long story. " * 140}
    assert api.client.post("/community/posts", json=post, headers=api.auth(user)).status_code == 201
    big = api.client.get("/community/posts", headers={"Accept-Encoding": "gzip"})
    assert big.headers["content-encoding"] == "gzip"
    assert int(big.headers["content-length"]) < len(big.content) / 2
    assert big.json()["posts"][0]["body"] == post["body"].strip()
    assert "content-encoding" not in api.client.get("/health", headers={"Accept-Encoding": "gzip"}).headers
    plain = api.client.get("/community/posts", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers and plain.json() == big.json()


def test_health_is_503_when_nothing_listens_at_the_database_address(new_engine, api):
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    new_engine(url=f"postgresql://postgres:postgres@127.0.0.1:{port}/postgres")
    assert is_busy(api.client.get("/health"))
    new_engine()
    assert api.client.get("/health").status_code == 200


def test_the_api_recovers_by_itself_after_a_database_outage(api):
    assert api.client.get("/health").status_code == 200
    name = psycopg.conninfo.conninfo_to_dict(api.database_url)["dbname"]
    allow = sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS {}")
    server = psycopg.conninfo.make_conninfo(api.database_url, dbname="postgres")
    with psycopg.connect(server, autocommit=True) as outside:
        outside.execute(allow.format(sql.Identifier(name), sql.SQL("false")))
        try:
            outside.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s", (name,))
            assert is_busy(api.client.get("/health"))
            assert is_busy(api.client.get("/community/posts"))
        finally:
            outside.execute(allow.format(sql.Identifier(name), sql.SQL("true")))
    assert api.client.get("/health").json()["status"] == "ok"
    assert api.client.get("/community/posts").status_code == 200
