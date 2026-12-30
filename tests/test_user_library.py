"""
/me library and Wrapped share tests (SQLite, no live database).
Run: .venv/Scripts/python.exe tests/test_user_library.py  (also works under pytest)
"""

import sys
import threading
import uuid
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
for path in (PROJECT_ROOT, BACKEND_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

compiles(ARRAY, "sqlite")(lambda element, compiler, **kw: "TEXT")
compiles(UUID, "sqlite")(lambda element, compiler, **kw: "TEXT")
compiles(JSONB, "sqlite")(lambda element, compiler, **kw: "TEXT")

import wrapped
from auth import AuthenticatedUser, require_user
from database.base import Base
from database.models import Drama, Profile, Rating, WatchlistItem, WrappedShare
from database.request_session import get_db
from user_library import router as library_router

app = FastAPI()
app.include_router(library_router)
app.include_router(wrapped.router)

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine, "connect")
def _sqlite_setup(dbapi_connection, _record):
    dbapi_connection.execute("PRAGMA foreign_keys=ON")
    dbapi_connection.create_function("gen_random_uuid", 0, lambda: str(uuid.uuid4()))


# SQLite can't return Postgres's server-generated UUID, so set it client-side here.
@event.listens_for(WrappedShare, "before_insert")
def _share_id(_mapper, _connection, target):
    if target.id is None:
        target.id = uuid.uuid4()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base.metadata.create_all(
    engine,
    tables=[t.__table__ for t in (Profile, Drama, WatchlistItem, Rating, WrappedShare)],
)


def override_get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


USER_A = AuthenticatedUser(id=uuid.uuid4(), email="a@example.com", role="authenticated")
USER_B = AuthenticatedUser(id=uuid.uuid4(), email="b@example.com", role="authenticated")
current_user: AuthenticatedUser | None = None


def override_require_user():
    if current_user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return current_user


app.dependency_overrides[get_db] = override_get_db
app.dependency_overrides[require_user] = override_require_user
client = TestClient(app)


def as_user(user):
    global current_user
    current_user = user


def setup_module():
    with SessionLocal() as db:
        db.add_all([
            Profile(id=USER_A.id, display_name="Alice"),
            Profile(id=USER_B.id, display_name="Bob"),
        ])
        for drama_id in (201, 202, 203):
            db.add(Drama(
                id=drama_id,
                source_key=f"drama-{drama_id}",
                catalog_index=drama_id,
                slug=f"drama-{drama_id}",
                title=f"Drama {drama_id}",
                image_id=f"img-{drama_id}",
                poster_thumbnail_key=f"dramas/{drama_id}/thumbnail.webp",
                rating_value=Decimal("8.5"),
                episodes=16,
            ))
        db.commit()


def test_library_is_private_per_user():
    as_user(USER_A)
    assert client.put("/me/watchlist/201", json={"status": "planned"}).status_code == 200
    assert client.put("/me/ratings/202", json={"rating": 9}).status_code == 200
    assert len(client.get("/me/watchlist").json()["items"]) == 2

    as_user(USER_B)
    assert client.get("/me/watchlist").json()["items"] == []
    assert client.get("/me/ratings").json()["items"] == []

    as_user(None)
    assert client.get("/me/watchlist").status_code == 401


def test_rating_adds_unlisted_drama_as_completed():
    as_user(USER_A)
    body = client.put("/me/ratings/203", json={"rating": 8}).json()
    item = body["watchlist_item"]
    assert item["status"] == "completed"
    # Nobody knows when it was watched, so Wrapped must not count it for this year.
    assert item["completed_at"] is None
    assert body["added_to_watchlist"] is True
    # Poster URLs name the bucket.
    assert "/storage/v1/object/public/drama-posters/dramas/203/" in item["drama"]["poster_thumbnail_url"]


def test_rating_keeps_the_chosen_status():
    as_user(USER_B)
    for status in ("dropped", "watching"):
        assert client.put("/me/watchlist/202", json={"status": status}).status_code == 200
        body = client.put("/me/ratings/202", json={"rating": 4}).json()
        item = body["watchlist_item"]
        assert body["added_to_watchlist"] is False
        assert item["status"] == status
        assert item["completed_at"] is None
    client.delete("/me/ratings/202")
    client.delete("/me/watchlist/202")


def test_library_saves_feed_the_taste_profile():
    import user_library

    calls = []
    user_library.taste_listener = lambda *args: calls.append(args)
    try:
        as_user(USER_B)
        client.put("/me/watchlist/201", json={"status": "planned"})
        client.put("/me/watchlist/201", json={"status": "dropped"})
        client.put("/me/ratings/201", json={"rating": 9})
        # Dropping isn't a taste; a planned add and a rating are.
        user_id = str(USER_B.id)
        assert calls == [(user_id, 201, "watchlist", None), (user_id, 201, "watched", 9.0)]

        def broken(*_args):
            raise RuntimeError("profile store down")

        user_library.taste_listener = broken
        assert client.put("/me/ratings/201", json={"rating": 7}).status_code == 200
    finally:
        user_library.taste_listener = None
        client.delete("/me/ratings/201")
        client.delete("/me/watchlist/201")


def test_double_save_is_safe():
    """Saving the same drama twice (double click) must not raise."""
    as_user(USER_B)
    for _ in range(2):
        assert client.put("/me/watchlist/203", json={"status": "watching"}).status_code == 200
    assert len(client.get("/me/watchlist").json()["items"]) == 1


def test_merge_adds_new_and_skips_existing():
    as_user(USER_A)
    response = client.post(
        "/me/watchlist/merge",
        json={"items": [{"drama_id": 201, "status": "completed"}, {"drama_id": 202, "status": "planned"}]},
    )
    assert response.status_code == 200
    statuses = {i["drama"]["drama_id"]: i["status"] for i in response.json()["items"]}
    assert statuses[201] == "planned", "existing item must not be overwritten"
    assert statuses[202] == "completed", "rating already completed it"

    bad = client.post("/me/watchlist/merge", json={"items": [{"drama_id": 999}]})
    assert bad.status_code == 400


def test_public_share_returns_snapshot_without_name():
    as_user(USER_A)
    snapshot = {"year": 2026, "unlocked": True, "finished": 5, "display_name": "Alice"}
    original = wrapped.build_wrapped
    wrapped.build_wrapped = lambda db, user_id, year: dict(snapshot)
    try:
        response = client.post("/me/wrapped/share", json={"year": 2026, "show_name": False})
    finally:
        wrapped.build_wrapped = original
    assert response.status_code == 200
    share_id = response.json()["share"]["id"]

    as_user(None)
    public = client.get(f"/wrapped/shares/{share_id}").json()
    assert public["stats"]["display_name"] is None
    assert public["stats"]["finished"] == 5
    assert set(public) == {"share", "stats"}
    assert client.get(f"/wrapped/shares/{uuid.uuid4()}").status_code == 404


def test_parallel_interaction_logs_keep_every_line():
    """20 threads log clicks at once; the log keeps all 20 lines."""
    import tempfile
    from analytics import AnalyticsTracker

    with tempfile.TemporaryDirectory() as folder:
        tracker = AnalyticsTracker.__new__(AnalyticsTracker)
        tracker.interactions_file = Path(folder) / "interactions.jsonl"
        tracker.interactions_file.touch()

        threads = [
            threading.Thread(
                target=tracker.log_interaction,
                kwargs={"user_id": "viewer_x", "drama_title": f"Drama {i}", "action": "click"},
            )
            for i in range(20)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(tracker.interactions_file.read_text(encoding="utf-8").splitlines()) == 20


def test_account_purge_keeps_other_users_log_lines():
    import json
    import tempfile
    import user_library

    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "interactions.jsonl"
        log.write_text('{"user_id": "gone"}\n{"user_id": "stays"}\nnot json\n', encoding="utf-8")
        user_library._purge_legacy_analytics(Path(folder), "gone")
        lines = log.read_text(encoding="utf-8").splitlines()
        assert [json.loads(lines[0])["user_id"], lines[1]] == ["stays", "not json"]
        assert not (Path(folder) / "interactions.jsonl.tmp").exists()


def test_avatar_removal_only_deletes_own_key():
    """A stored avatar_path pointing at someone else's file must not be deleted."""
    import user_library

    victim_key = f"{USER_B.id}/avatar"
    with SessionLocal() as db:
        db.get(Profile, USER_A.id).avatar_path = victim_key
        db.commit()

    deleted = []

    class Ok:
        status_code = 200

    original = user_library.requests.delete
    user_library.requests.delete = lambda url, **kw: deleted.append(url) or Ok()
    try:
        as_user(USER_A)
        response = client.patch("/me/profile", json={"avatar_path": None})
    finally:
        user_library.requests.delete = original
    assert response.status_code == 200
    assert deleted and deleted[0].endswith(f"/avatars/{USER_A.id}/avatar")
    assert str(USER_B.id) not in deleted[0]


def test_profile_ids_cannot_leave_the_profile_folder():
    from user_profile import UserProfileManager
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        manager = UserProfileManager(folder)
        assert manager.get_profile_path("viewer_0123abcd").endswith("viewer_0123abcd.json")
        for bad in (f"./{USER_A.id}", "../analytics/user_stats", "a/b", "", "x" * 65):
            try:
                manager.get_profile_path(bad)
            except ValueError:
                continue
            raise AssertionError(f"accepted {bad!r}")


if __name__ == "__main__":
    setup_module()
    tests = [obj for name, obj in list(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
        print(f"ok  {test.__name__}")
    print(f"\nAll {len(tests)} library tests passed.")
