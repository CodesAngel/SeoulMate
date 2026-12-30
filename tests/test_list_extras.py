"""Private notes, shared lists and watch stats (SQLite, no live database)."""

import sys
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

from auth import AuthenticatedUser, require_user
from database.base import Base
from database.models import (
    CommunityPost, Drama, DramaGenre, DramaNote, Genre, ListShare, Profile, Rating, WatchlistItem,
)
from database.request_session import get_db
from list_extras import router as list_extras_router
from user_library import router as library_router

app = FastAPI()
app.include_router(library_router)
app.include_router(list_extras_router)

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine, "connect")
def _sqlite_setup(dbapi_connection, _record):
    dbapi_connection.execute("PRAGMA foreign_keys=ON")
    dbapi_connection.create_function("gen_random_uuid", 0, lambda: str(uuid.uuid4()))


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base.metadata.create_all(
    engine,
    tables=[t.__table__ for t in (Profile, Drama, Genre, DramaGenre, WatchlistItem, Rating, CommunityPost, DramaNote, ListShare)],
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
        db.add_all([Profile(id=USER_A.id, display_name="Alice"), Profile(id=USER_B.id, display_name="Bob")])
        db.add_all([Genre(id=1, name="Mystery"), Genre(id=2, name="Drama")])
        for drama_id, duration in ((301, "1 hr. 10 min."), (302, "30 min."), (303, None), (304, None), (305, None)):
            db.add(Drama(
                id=drama_id, source_key=f"d{drama_id}", catalog_index=drama_id, slug=f"d{drama_id}",
                title=f"Drama {drama_id}", image_id=f"img{drama_id}", episodes=12, duration=duration,
            ))
        db.flush()
        db.add_all([DramaGenre(drama_id=301, genre_id=genre_id) for genre_id in (1, 2)])
        db.commit()


def test_a_note_is_private_and_an_empty_one_is_deleted():
    as_user(USER_A)
    assert client.get("/me/notes/301").json() == {"body": ""}
    assert client.put("/me/notes/301", json={"body": "  Watch slowly  "}).json() == {"body": "Watch slowly"}
    assert client.put("/me/notes/301", json={"body": "Mr. Gu!"}).status_code == 200
    as_user(USER_B)
    assert client.get("/me/notes/301").json() == {"body": ""}
    as_user(USER_A)
    assert client.get("/me/notes/301").json() == {"body": "Mr. Gu!"}
    assert client.put("/me/notes/301", json={"body": "  "}).json() == {"body": ""}
    assert client.get("/me/notes/301").json() == {"body": ""}
    assert client.put("/me/notes/301", json={"body": "x" * 1001}).status_code == 422
    assert client.put("/me/notes/999", json={"body": "x"}).status_code == 404
    as_user(None)
    assert client.get("/me/notes/301").status_code == 401


def test_shared_list_shows_only_dramas_and_stops_when_asked():
    as_user(USER_A)
    for drama_id, status in ((301, "watching"), (302, "planned"), (303, "completed"), (304, "paused"), (305, "dropped")):
        client.put(f"/me/watchlist/{drama_id}", json={"status": status})
    client.put("/me/notes/301", json={"body": "secret note"})
    client.patch("/me/watchlist/301/progress", json={"episodes_watched": 5})
    assert client.get("/me/list-share").json() == {"share": None}
    share = client.post("/me/list-share", json={"show_name": True}).json()["share"]

    as_user(None)
    reply = client.get(f"/lists/shared/{share['id']}")
    shared = reply.json()
    assert shared["name"] == "Alice"
    assert {k: [d["Title"] for d in v] for k, v in shared["lists"].items()} == {
        "watching": ["Drama 301"], "planned": ["Drama 302"], "completed": ["Drama 303"],
    }
    for private in ("secret", "episodes_watched", str(USER_A.id), "a@example.com", "rating\":"):
        assert private not in reply.text

    as_user(USER_A)
    again = client.post("/me/list-share", json={"show_name": False}).json()["share"]
    assert again["id"] == share["id"]
    assert client.get(f"/lists/shared/{share['id']}").json()["name"] is None
    as_user(USER_B)
    client.delete("/me/list-share")  # only ever their own
    assert client.get(f"/lists/shared/{share['id']}").status_code == 200
    as_user(USER_A)
    assert client.delete("/me/list-share").status_code == 204
    assert client.get(f"/lists/shared/{share['id']}").status_code == 404
    assert client.get("/lists/shared/not-an-id").status_code == 404


def test_watch_stats_count_real_episode_lengths():
    as_user(USER_A)
    client.put("/me/watchlist/301", json={"status": "completed"})
    client.put("/me/watchlist/302", json={"status": "watching"})
    client.patch("/me/watchlist/302/progress", json={"episodes_watched": 4})
    client.put("/me/ratings/301", json={"rating": 9})
    stats = client.get("/me/watch-stats").json()
    # 12 x 70 min + 4 x 30 min + 12 x 60 min (303, no length known)
    assert stats["hours"] == 28
    assert (stats["finished"], stats["ratings"], stats["reviews"], stats["longest_finished"]) == (2, 1, 0, 12)
    assert stats["top_genre"] == {"name": "Mystery", "count": 1}
    as_user(USER_B)
    assert client.get("/me/watch-stats").json() == {
        "hours": 0, "finished": 0, "ratings": 0, "reviews": 0, "longest_finished": 0, "top_genre": None,
    }
