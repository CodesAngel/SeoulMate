"""Integration tests: the real migrations, access rules and routes on a real PostgreSQL.

Set SEOULMATE_TEST_DATABASE_URL to a throwaway local server, for example
postgresql://postgres:postgres@localhost:5432/postgres. Each test module gets its own new
database, dropped afterwards. Without the variable these tests are skipped.
"""

import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from psycopg import sql
from sqlalchemy.engine import make_url

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
STUB = Path(__file__).with_name("supabase_stub.sql")
for path in (PROJECT_ROOT, BACKEND_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

SERVER_URL = os.environ.get("SEOULMATE_TEST_DATABASE_URL", "")


def pytest_collection_modifyitems(items):
    if SERVER_URL:
        return
    skip = pytest.mark.skip(reason="needs SEOULMATE_TEST_DATABASE_URL (a throwaway PostgreSQL)")
    for item in items:
        if Path(item.fspath).parent == Path(__file__).parent:
            item.add_marker(skip)


def with_database(name: str) -> str:
    return make_url(SERVER_URL).set(database=name).render_as_string(hide_password=False)


def alembic(url: str, *args: str) -> str:
    """Run Alembic the way the server does, against this database."""
    done = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=PROJECT_ROOT, env={**os.environ, "DATABASE_URL": url}, capture_output=True, text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


@pytest.fixture(scope="module")
def empty_database():
    """URL of a new database with only the Supabase stand-in: no tables of ours yet."""
    host = make_url(SERVER_URL).host
    assert host in ("localhost", "127.0.0.1"), f"refusing to create test databases on {host}"
    name = f"seoulmate_test_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(SERVER_URL, autocommit=True) as server:
        server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    url = with_database(name)
    try:
        with psycopg.connect(url) as connection:
            connection.execute(STUB.read_text(encoding="utf-8"))
        yield url
    finally:
        with psycopg.connect(SERVER_URL, autocommit=True) as server:
            server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture(scope="module")
def database_url(empty_database):
    """URL of a new database at the newest migration."""
    alembic(empty_database, "upgrade", "head")
    return empty_database


class Api:
    """The real routes and middleware with real tokens; only the search model is left out."""

    def __init__(self, client, database_url, signing_key, issuer):
        self.client = client
        self.database_url = database_url
        self._key = signing_key
        self._issuer = issuer

    def new_user(self, name: str = "Test user") -> str:
        """Sign somebody up the way Supabase does; our trigger creates the profile."""
        user_id = str(uuid.uuid4())
        with psycopg.connect(self.database_url) as connection:
            connection.execute(
                "INSERT INTO auth.users (id, email, raw_user_meta_data) VALUES (%s, %s, jsonb_build_object('display_name', %s::text))",
                (user_id, f"{user_id[:8]}@example.com", name),
            )
        return user_id

    def sql(self, query: str, values=()) -> list[tuple]:
        """Run one statement as the database owner, outside the API."""
        with psycopg.connect(self.database_url) as connection:
            cursor = connection.execute(query, values)
            return cursor.fetchall() if cursor.description else []

    def new_drama(self, title: str, episodes: int | None = 16, genres=(), duration: str = "1 hr.") -> int:
        """Add a catalog drama; genres are created when needed."""
        key = uuid.uuid4().hex
        [(drama_id,)] = self.sql(
            """INSERT INTO dramas (source_key, catalog_index, slug, title, image_id, episodes, duration)
               SELECT %s, coalesce(max(catalog_index), 0) + 1, %s, %s, %s, %s, %s FROM dramas RETURNING id""",
            (key, key, title, key, episodes, duration),
        )
        for name in genres:
            self.sql("INSERT INTO genres (name) VALUES (%s) ON CONFLICT DO NOTHING", (name,))
            self.sql("INSERT INTO drama_genres SELECT %s, id FROM genres WHERE name = %s", (drama_id, name))
        return drama_id

    def auth(self, user_id: str, key=None, **claims) -> dict[str, str]:
        """Headers with a signed access token. Extra claims replace the normal ones; `key` signs it with another key."""
        payload = {
            "sub": user_id, "role": "authenticated", "aud": "authenticated",
            "iss": self._issuer, "exp": int(time.time()) + 600, **claims,
        }
        return {"Authorization": f"Bearer {jwt.encode(payload, key or self._key, algorithm='ES256')}"}


@pytest.fixture(scope="module")
def api(database_url):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import auth
    from community import community_router
    from database import session as database
    from database.settings import get_database_settings
    from latency import LATENCY
    from list_extras import router as list_extras_router
    from moderation import router as moderation_router
    from rate_limit import LIMITER
    from server import set_up_server
    from user_library import router as library_router
    from wrapped import router as wrapped_router

    key = ec.generate_private_key(ec.SECP256R1())

    class SigningKeys:
        def get_signing_key_from_jwt(self, _token):
            return type("Key", (), {"key": key.public_key()})()

    old_engine, old_keys = database.engine, auth.get_jwks_client
    # The same driver as production; settings only rewrite the URL they read themselves.
    database.use_api_timeouts(database_url.replace("postgresql://", "postgresql+psycopg://", 1))
    auth.get_jwks_client = lambda: SigningKeys()

    app = FastAPI()
    set_up_server(app, ["http://localhost:3000"])
    for router in (library_router, community_router, moderation_router, wrapped_router, list_extras_router):
        app.include_router(router)
    LIMITER.clear()
    issuer = f"{get_database_settings().supabase_url.rstrip('/')}/auth/v1"
    try:
        # A documentation address, so the per-visitor limits see a normal visitor.
        with TestClient(app, client=("203.0.113.9", 50000), raise_server_exceptions=False) as client:
            yield Api(client, database_url, key, issuer)
    finally:
        database.engine.dispose()
        database.engine = old_engine
        database.SessionLocal.configure(bind=old_engine)
        auth.get_jwks_client = old_keys
        LIMITER.enabled = False
        LIMITER.clear()
        LATENCY.clear()
