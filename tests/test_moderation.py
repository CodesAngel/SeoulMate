"""Reports, hidden posts and comments, and who may do what (SQLite; tests/integration has PostgreSQL)."""

import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# SQLite DDL shims for PostgreSQL types
for kind in (ARRAY, UUID, JSONB):
    compiles(kind, "sqlite")(lambda element, compiler, **kw: "TEXT")

from auth import AuthenticatedUser, optional_user, require_user
from community import community_router
from database.base import Base
from database.models import (
    CommunityComment,
    CommunityPost,
    CommunityReaction,
    CommunityReport,
    Drama,
    Moderator,
    Profile,
)
from database.request_session import get_db
from moderation import router as moderation_router

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
statements: list[str] = []


@event.listens_for(engine, "connect")
def set_up_sqlite(connection, _record):
    connection.execute("PRAGMA foreign_keys=ON")
    connection.create_function("gen_random_uuid", 0, lambda: str(uuid.uuid4()))


@event.listens_for(engine, "before_cursor_execute")
def remember(_connection, _cursor, statement, *_rest):
    statements.append(statement)


TABLES = [
    model.__table__
    for model in (
        Profile, Drama, CommunityPost, CommunityComment, CommunityReaction, Moderator, CommunityReport,
    )
]
Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

app = FastAPI()
app.include_router(community_router)
app.include_router(moderation_router)
signed_in: dict[str, uuid.UUID | None] = {"id": None}


def fake_optional_user():
    return AuthenticatedUser(id=signed_in["id"], role="authenticated") if signed_in["id"] else None


def fake_require_user():
    user = fake_optional_user()
    if not user:
        raise HTTPException(401, detail="Authentication required")
    return user


def fake_db():
    with Session() as db:
        yield db


app.dependency_overrides |= {
    get_db: fake_db, optional_user: fake_optional_user, require_user: fake_require_user,
}
client = TestClient(app)

NAMES = ("author", "commenter", "reader", "moderator")


@pytest.fixture
def world():
    """One post with one comment, and four people."""
    Base.metadata.create_all(engine, tables=TABLES)
    people = {name: uuid.uuid4() for name in NAMES}
    with Session() as db:
        db.add_all(Profile(id=id_, display_name=name, avatar_path=f"{name}.jpg") for name, id_ in people.items())
        db.commit()
        db.add(Moderator(user_id=people["moderator"]))
        db.commit()
    signed_in["id"] = None
    here = World(people)
    here.post = here.as_("author").post(
        "/community/posts", json={"title": "A title", "body": "The post", "post_type": "review"}
    ).json()["id"]
    here.comment = here.as_("commenter").post(
        f"/community/posts/{here.post}/comments", json={"body": "The comment"}
    ).json()["id"]
    yield here
    signed_in["id"] = None
    Base.metadata.drop_all(engine, tables=TABLES)


class World:
    post: str
    comment: str

    def __init__(self, people):
        self.people = people

    def as_(self, name: str | None):
        signed_in["id"] = self.people[name] if name else None
        return client

    def hide(self, kind: str, reason: str | None = "Off topic", hidden: bool = True):
        target = self.post if kind == "posts" else self.comment
        answer = self.as_("moderator").put(
            f"/community/moderation/{kind}/{target}/hidden", json={"hidden": hidden, "reason": reason}
        )
        assert answer.status_code == 200, answer.text
        return answer.json()

    def report(self, name: str | None, kind: str = "posts", **body):
        target = self.post if kind == "posts" else self.comment
        return self.as_(name).post(f"/community/{kind}/{target}/report", json={"reason": "spam", **body})

    def reports(self) -> list[CommunityReport]:
        with Session() as db:
            return list(db.scalars(select(CommunityReport).order_by(CommunityReport.created_at)))

    def queue(self) -> dict:
        answer = self.as_("moderator").get("/community/moderation/queue")
        assert answer.status_code == 200, answer.text
        return answer.json()

    def comments(self, name: str | None) -> list[dict]:
        return self.as_(name).get(f"/community/posts/{self.post}/comments").json()


# ---------- reporting ----------


def test_a_member_can_report_a_post_and_a_comment(world):
    assert world.report("reader", reason="abuse", details="  Calls people\n names ").status_code == 200
    assert world.report("reader", "comments", reason="spoiler").json() == {"reported": True}
    on_post, on_comment = world.reports()
    assert (str(on_post.post_id), on_post.comment_id, on_post.reason) == (world.post, None, "abuse")
    assert (on_post.details, on_post.status) == ("Calls people names", "open")
    assert (on_comment.post_id, str(on_comment.comment_id), on_comment.details) == (None, world.comment, None)


def test_reporting_needs_an_account_a_known_reason_and_something_to_report(world):
    assert world.report(None).status_code == 401
    assert world.report("reader", reason="boring").status_code == 422
    assert world.report("reader", details="x" * 501).status_code == 422
    assert world.report("reader", details="x" * 500).status_code == 200
    for kind in ("posts", "comments"):
        assert client.post(f"/community/{kind}/{uuid.uuid4()}/report", json={"reason": "spam"}).status_code == 404


def test_nobody_reports_their_own_words(world):
    assert world.report("author").status_code == 400
    assert world.report("commenter", "comments").status_code == 400
    assert world.report("author", "comments").status_code == 200  # somebody else's, under their post
    assert len(world.reports()) == 1


def test_reporting_twice_keeps_one_report(world):
    for kind in ("posts", "comments"):
        assert world.report("reader", kind).status_code == 200
        assert world.report("reader", kind, reason="other").status_code == 200
    assert [report.reason for report in world.reports()] == ["spam", "spam"]


# ---------- who is a moderator ----------


def test_only_moderators_reach_the_moderator_routes(world):
    calls = [
        ("GET", "queue", None),
        *(
            call
            for kind, id_ in (("posts", world.post), ("comments", world.comment))
            for call in (
                ("PUT", f"{kind}/{id_}/hidden", {"hidden": True}),
                ("PUT", f"{kind}/{id_}/hidden", {"hidden": False}),
                ("POST", f"{kind}/{id_}/dismiss", None),
            )
        ),
    ]
    world.report("reader")
    for name, expected in ((None, 401), ("reader", 403), ("author", 403), ("commenter", 403)):
        for method, path, body in calls:
            answer = world.as_(name).request(method, f"/community/moderation/{path}", json=body)
            assert answer.status_code == expected, (name, method, path)
    assert [report.status for report in world.reports()] == ["open"]
    assert world.as_(None).get(f"/community/posts/{world.post}").status_code == 200


def test_everybody_can_ask_whether_they_are_a_moderator(world):
    assert world.as_(None).get("/community/moderation/me").status_code == 401
    assert world.as_("reader").get("/community/moderation/me").json() == {"is_moderator": False}
    assert world.as_("moderator").get("/community/moderation/me").json() == {"is_moderator": True}


# ---------- the queue ----------


def test_the_queue_groups_reports_and_never_says_who(world):
    world.report("reader", "comments", reason="abuse")
    world.report("reader", details="First")
    world.report("commenter", reason="other", details="Second")
    queue = world.queue()
    post, comment = queue["open"]
    assert (post["kind"], post["id"], post["report_count"]) == ("posts", world.post, 2)
    assert [(r["reason"], r["details"]) for r in post["reports"]] == [("spam", "First"), ("other", "Second")]
    assert (post["title"], post["body"], post["author"]["display_name"]) == ("A title", "The post", "author")
    assert (comment["kind"], comment["id"], comment["post_id"]) == ("comments", world.comment, world.post)
    assert (comment["title"], comment["body"], comment["author"]["display_name"]) == (
        "A title", "The comment", "commenter",
    )
    assert queue["hidden"] == []
    text = str(queue)
    assert str(world.people["reader"]) not in text and "reader" not in text


def test_dismissing_closes_the_reports_and_keeps_the_post(world):
    world.report("reader")
    world.report("reader", "comments")
    path = f"/community/moderation/posts/{world.post}/dismiss"
    assert world.as_("moderator").post(path).json() == {"dismissed": 1}
    assert client.post(path).json() == {"dismissed": 0}
    on_post, on_comment = world.reports()
    assert (on_post.status, on_post.resolved_by) == ("dismissed", world.people["moderator"])
    assert on_post.resolved_at is not None
    assert on_comment.status == "open"
    assert [item["kind"] for item in world.queue()["open"]] == ["comments"]
    assert world.as_(None).get(f"/community/posts/{world.post}").status_code == 200


def test_hiding_and_restoring(world):
    world.report("reader")
    world.report("commenter")
    assert world.hide("posts", "  Not   kind ") == {"is_hidden": True, "hidden_reason": "Not kind"}
    assert {report.status for report in world.reports()} == {"resolved"}
    queue = world.queue()
    assert queue["open"] == []
    assert [(item["id"], item["hidden_reason"]) for item in queue["hidden"]] == [(world.post, "Not kind")]

    first = queue["hidden"][0]["hidden_at"]
    world.hide("posts", None)  # again: only the reason changes
    assert [(i["hidden_at"], i["hidden_reason"]) for i in world.queue()["hidden"]] == [(first, None)]

    assert world.hide("posts", "ignored", hidden=False) == {"is_hidden": False, "hidden_reason": None}
    with Session() as db:
        post = db.get(CommunityPost, uuid.UUID(world.post))
        assert (post.hidden_at, post.hidden_by, post.hidden_reason) == (None, None, None)
    assert world.queue() == {"open": [], "hidden": []}
    assert world.as_(None).get("/community/posts").json()["total"] == 1


def test_hiding_checks_its_input(world):
    path = f"/community/moderation/posts/{world.post}/hidden"
    moderator = world.as_("moderator")
    assert moderator.put(path, json={"hidden": True, "reason": "x" * 201}).status_code == 422
    assert moderator.put(path, json={"reason": "spam"}).status_code == 422
    assert moderator.put(f"/community/moderation/users/{world.post}/hidden", json={"hidden": True}).status_code == 422
    for kind in ("posts", "comments"):
        answer = moderator.put(f"/community/moderation/{kind}/{uuid.uuid4()}/hidden", json={"hidden": True})
        assert answer.status_code == 404


def test_a_report_that_arrives_while_hiding_does_not_show_twice(world):
    world.hide("posts")
    with Session() as db:
        db.add(CommunityReport(reporter_id=world.people["reader"], post_id=uuid.UUID(world.post), reason="spam"))
        db.commit()
    queue = world.queue()
    assert (len(queue["open"]), len(queue["hidden"])) == (0, 1)


# ---------- what is hidden stays hidden ----------


def test_a_hidden_post_is_gone_from_every_list_for_everybody(world):
    world.hide("posts")
    for name in (None, *NAMES):
        for query in ("", "?sort=recent", "?search=title", "?post_type=review"):
            found = world.as_(name).get(f"/community/posts{query}").json()
            assert (found["posts"], found["total"]) == ([], 0), (name, query)
        assert client.get("/community/trending").json() == []


def test_a_hidden_post_opens_only_for_its_author_and_moderators(world):
    before = world.as_("author").get(f"/community/posts/{world.post}").json()
    assert (before["is_hidden"], before["hidden_reason"]) == (False, None)
    world.hide("posts", "Off topic")
    for name in (None, "reader", "commenter"):
        answer = world.as_(name).get(f"/community/posts/{world.post}")
        assert answer.status_code == 404
        # The same words as for a post that never existed.
        assert answer.json() == client.get(f"/community/posts/{uuid.uuid4()}").json()
        assert world.comments(name) == []
    for name in ("author", "moderator"):
        shown = world.as_(name).get(f"/community/posts/{world.post}").json()
        assert (shown["is_hidden"], shown["hidden_reason"]) == (True, "Off topic")
        assert [comment["id"] for comment in world.comments(name)] == [world.comment]


def test_nobody_can_act_on_a_hidden_post_except_delete_their_own(world):
    world.hide("posts")
    post = f"/community/posts/{world.post}"
    calls = [
        ("PATCH", post, {"title": "New"}),
        ("POST", f"{post}/comments", {"body": "Hi"}),
        ("PUT", f"{post}/like", None),
        ("DELETE", f"{post}/like", None),
    ]
    for name, expected in ((None, 401), ("reader", 404), ("commenter", 404), ("author", 403), ("moderator", 403)):
        for method, path, body in calls:
            assert world.as_(name).request(method, path, json=body).status_code == expected, (name, method, path)
    assert world.report("reader").status_code == 404
    assert world.report("moderator").status_code == 403
    assert world.report("author").status_code == 400
    assert world.reports() == []

    assert world.as_("reader").delete(post).status_code == 404
    assert world.as_("moderator").delete(post).status_code == 403
    assert world.as_("author").delete(post).status_code == 204
    assert world.queue()["hidden"] == []


def test_a_hidden_comment_shows_only_for_its_author_and_moderators(world):
    assert client.get(f"/community/posts/{world.post}").json()["comment_count"] == 1
    assert "commenter.jpg" in str(client.get("/community/trending").json()[0]["participant_avatars"])
    world.hide("comments", "Rude")
    for name in (None, "reader", "author"):
        assert world.comments(name) == []
    for name in ("commenter", "moderator"):
        (comment,) = world.comments(name)
        assert (comment["is_hidden"], comment["hidden_reason"]) == (True, "Rude")
    for name in (None, *NAMES):
        assert world.as_(name).get(f"/community/posts/{world.post}").json()["comment_count"] == 0
        assert client.get("/community/posts").json()["posts"][0]["comment_count"] == 0
        trending = client.get("/community/trending").json()[0]
        assert trending["comment_count"] == 0
        assert "commenter.jpg" not in str(trending["participant_avatars"])
    edited = world.as_("author").patch(f"/community/posts/{world.post}", json={"title": "Other"})
    assert edited.json()["comment_count"] == 0


def test_nobody_can_act_on_a_hidden_comment_except_delete_their_own(world):
    world.hide("comments")
    path = f"/community/comments/{world.comment}"
    for name, expected in ((None, 401), ("reader", 404), ("author", 404), ("moderator", 403), ("commenter", 403)):
        assert world.as_(name).patch(path, json={"body": "New"}).status_code == expected, name
    assert world.report("reader", "comments").status_code == 404
    assert world.report("moderator", "comments").status_code == 403
    assert world.as_("reader").delete(path).status_code == 404
    assert world.as_("moderator").delete(path).status_code == 403
    assert world.as_("commenter").delete(path).status_code == 204


def test_comments_under_a_hidden_post_go_with_it(world):
    world.hide("posts")
    assert world.report("reader", "comments").status_code == 404
    path = f"/community/comments/{world.comment}"
    assert world.as_("reader").patch(path, json={"body": "New"}).status_code == 404
    # Their own words stay theirs to take away.
    assert world.as_("commenter").delete(path).status_code == 204


def test_a_former_moderator_loses_access_at_once(world):
    world.hide("posts")
    with Session() as db:
        db.delete(db.get(Moderator, world.people["moderator"]))
        db.commit()
    assert world.as_("moderator").get("/community/moderation/queue").status_code == 403
    assert client.get(f"/community/posts/{world.post}").status_code == 404


def test_deleting_an_account_keeps_what_the_moderator_hid(world):
    world.report("reader")
    world.hide("posts")
    with Session() as db:
        db.delete(db.get(Profile, world.people["moderator"]))
        db.delete(db.get(Profile, world.people["reader"]))
        db.commit()
        post = db.get(CommunityPost, uuid.UUID(world.post))
        assert post.hidden_at is not None and post.hidden_by is None
        assert db.scalars(select(CommunityReport)).all() == []


# ---------- speed ----------


def test_ordinary_requests_never_look_up_moderators(world):
    """Each query costs about 117 ms live."""
    reader = world.as_("reader")
    statements.clear()
    reader.get("/community/posts")
    reader.get("/community/trending")
    reader.get(f"/community/posts/{world.post}")
    reader.get(f"/community/posts/{world.post}/comments")
    reader.put(f"/community/posts/{world.post}/like")
    reader.post(f"/community/posts/{world.post}/comments", json={"body": "Hi"})
    world.report("reader")
    assert statements and not any("moderators" in statement for statement in statements)

    # Its author can see it anyway, so that needs no lookup either.
    with Session() as db:
        db.get(CommunityPost, uuid.UUID(world.post)).hidden_at = datetime.now(timezone.utc)
        db.commit()
    statements.clear()
    assert world.as_("author").get(f"/community/posts/{world.post}").status_code == 200
    assert not any("moderators" in statement for statement in statements)
