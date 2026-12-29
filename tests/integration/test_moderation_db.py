"""Moderation on a real PostgreSQL: the migration, Supabase's own access rules, and the API with real tokens."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from conftest import PROJECT_ROOT, alembic

PREVIOUS, NEW = "c3f7b1d8e256", "e4b9c2a7d615"
ONLY_THE_API = ("moderators", "community_reports")


def run(url: str, statement: str, *values):
    with psycopg.connect(url) as connection:
        cursor = connection.execute(statement, values)
        return cursor.fetchall() if cursor.description else None


def as_role(url: str, role: str, statement: str, user_id: str | None = None):
    """What somebody with Supabase's public key gets. role "anon" is a visitor, "authenticated" a member."""
    with psycopg.connect(url) as connection:
        connection.execute("SELECT set_config('request.jwt.claim.sub', %s, false)", (user_id or "",))
        connection.execute(f"SET ROLE {role}")
        cursor = connection.execute(statement)
        return cursor.fetchall() if cursor.description else None


def sign_up(url: str, name: str) -> str:
    return str(
        run(
            url,
            "INSERT INTO auth.users (id, email, raw_user_meta_data) "
            "VALUES (gen_random_uuid(), %s, jsonb_build_object('display_name', %s::text)) RETURNING id",
            f"{name.lower()}@example.com", name,
        )[0][0]
    )


def write_post(url: str, author: str, title: str = "A title") -> str:
    return str(
        run(
            url,
            "INSERT INTO community_posts (user_id, post_type, title, body) VALUES (%s, 'review', %s, 'Body') RETURNING id",
            author, title,
        )[0][0]
    )


def write_comment(url: str, post: str, author: str, body: str = "A comment") -> str:
    return str(
        run(
            url,
            "INSERT INTO community_comments (post_id, user_id, body) VALUES (%s, %s, %s) RETURNING id",
            post, author, body,
        )[0][0]
    )


# ---------- the migration ----------


def columns(url: str) -> set[str]:
    return {
        f"{table}.{column}"
        for table, column in run(
            url, "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'"
        )
    }


def test_the_migration_goes_up_down_and_up_again(empty_database):
    url = empty_database
    # Supabase gives new tables to everybody by default; the migration has to take that back.
    run(url, "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO anon, authenticated")
    alembic(url, "upgrade", PREVIOUS)
    before = columns(url)
    author = sign_up(url, "Author")
    post = write_post(url, author)
    write_comment(url, post, author)

    alembic(url, "upgrade", NEW)
    added = columns(url) - before
    for table in ("community_posts", "community_comments"):
        assert {f"{table}.hidden_at", f"{table}.hidden_by", f"{table}.hidden_reason"} <= added
    assert as_role(url, "anon", "SELECT count(*) FROM community_posts") == [(1,)]
    # What the previous version of the API writes still works.
    write_comment(url, write_post(url, author), author)
    for table in ONLY_THE_API:
        for role in ("anon", "authenticated"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                as_role(url, role, f"SELECT * FROM {table}", author)

    run(url, "UPDATE community_posts SET hidden_at = now() WHERE id = %s", post)
    assert as_role(url, "anon", "SELECT count(*) FROM community_posts") == [(1,)]

    alembic(url, "downgrade", PREVIOUS)
    assert columns(url) == before
    assert as_role(url, "anon", "SELECT count(*) FROM community_posts") == [(2,)]
    assert as_role(url, "anon", "SELECT count(*) FROM community_comments") == [(2,)]

    alembic(url, "upgrade", "head")
    assert columns(url) >= before | added
    assert as_role(url, "anon", "SELECT count(*) FROM community_posts") == [(2,)]


def test_the_models_match_what_the_migration_made(database_url):
    from sqlalchemy import create_engine
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from database import models  # noqa: F401
    from database.base import Base

    engine = create_engine(database_url.replace("postgresql://", "postgresql+psycopg://", 1))
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(
                connection,
                opts={
                    "compare_type": True,
                    "include_object": lambda item, *_: not getattr(item, "info", {}).get("skip_autogenerate"),
                },
            )
            differences = [str(difference) for difference in compare_metadata(context, Base.metadata)]
    finally:
        engine.dispose()
    # A few older community indexes were already missing; none of this is ours.
    ours = ("moderators", "community_reports", "hidden_")
    assert [text for text in differences if any(name in text for name in ours)] == []


# ---------- Supabase's own REST API ----------


@pytest.fixture(scope="module")
def rows(database_url):
    run(database_url, "DELETE FROM auth.users")  # whatever the migration test left
    author, member = sign_up(database_url, "Author"), sign_up(database_url, "Member")
    open_post, hidden_post = write_post(database_url, author, "Open"), write_post(database_url, author, "Hidden")
    write_comment(database_url, open_post, member, "Open")
    hidden_comment = write_comment(database_url, open_post, member, "Hidden")
    write_comment(database_url, hidden_post, member, "Under a hidden post")
    run(database_url, "UPDATE community_posts SET hidden_at = now(), hidden_reason = 'Secret' WHERE id = %s", hidden_post)
    run(database_url, "UPDATE community_comments SET hidden_at = now() WHERE id = %s", hidden_comment)
    run(database_url, "INSERT INTO moderators (user_id) VALUES (%s)", member)
    run(
        database_url,
        "INSERT INTO community_reports (reporter_id, post_id, reason) VALUES (%s, %s, 'spam')", member, open_post,
    )
    return {"author": author, "member": member}


@pytest.mark.parametrize("who", [None, "author", "member"])
def test_supabase_shows_nothing_hidden(database_url, rows, who):
    # Not to its author or a moderator either: they get it from our API.
    role, user = ("authenticated", rows[who]) if who else ("anon", None)
    assert as_role(database_url, role, "SELECT title FROM community_posts", user) == [("Open",)]
    assert as_role(database_url, role, "SELECT body FROM community_comments", user) == [("Open",)]
    assert as_role(database_url, role, "SELECT 1 FROM community_posts WHERE hidden_reason IS NOT NULL", user) == []


@pytest.mark.parametrize("who", [None, "author", "member"])
@pytest.mark.parametrize(
    "statement",
    [
        *(f"SELECT * FROM {table}" for table in ONLY_THE_API),
        *(f"DELETE FROM {table}" for table in ONLY_THE_API),
        "INSERT INTO moderators (user_id) VALUES (auth.uid())",
        "INSERT INTO community_reports (reporter_id, post_id, reason) SELECT auth.uid(), id, 'spam' FROM community_posts",
        "UPDATE community_reports SET status = 'dismissed'",
        "UPDATE community_posts SET hidden_at = NULL",
        "UPDATE community_comments SET hidden_at = NULL",
    ],
)
def test_supabase_allows_no_moderation(database_url, rows, who, statement):
    role, user = ("authenticated", rows[who]) if who else ("anon", None)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        as_role(database_url, role, statement, user)


def test_the_database_refuses_impossible_reports(database_url, rows):
    post = run(database_url, "SELECT id FROM community_posts WHERE title = 'Hidden'")[0][0]
    comment = run(database_url, "SELECT id FROM community_comments LIMIT 1")[0][0]
    insert = "INSERT INTO community_reports (reporter_id, post_id, comment_id, reason, details) VALUES (%s, %s, %s, %s, %s)"
    for post_id, comment_id, reason, details in (
        (None, None, "spam", None), (post, comment, "spam", None), (post, None, "boring", None), (post, None, "spam", "x" * 501),
    ):
        with pytest.raises(psycopg.errors.CheckViolation):
            run(database_url, insert, rows["author"], post_id, comment_id, reason, details)


# ---------- the script ----------


def set_moderator(url: str, *arguments: str) -> tuple[int, str]:
    done = subprocess.run(
        [sys.executable, "scripts/set_moderator.py", *arguments],
        cwd=PROJECT_ROOT, env={**os.environ, "DATABASE_URL": url}, capture_output=True, text=True,
    )
    assert "Traceback" not in done.stderr, done.stderr
    return done.returncode, (done.stdout + done.stderr).strip()


def test_the_script_adds_lists_and_removes(database_url, rows):
    author = rows["author"]
    assert set_moderator(database_url, "add", "AUTHOR@example.com") == (
        0, "Author (author@example.com) is now a moderator.",
    )
    assert set_moderator(database_url, "add", author) == (0, "Author (author@example.com) is already a moderator.")
    assert author in set_moderator(database_url, "list")[1]
    assert set_moderator(database_url, "remove", author) == (0, "Author (author@example.com) is no longer a moderator.")
    assert set_moderator(database_url, "remove", author) == (0, "Author (author@example.com) is not a moderator.")
    assert author not in set_moderator(database_url, "list")[1]


def test_the_script_explains_what_is_wrong(database_url):
    for arguments, words in (
        (("add", "nobody@example.com"), "No account found"),
        (("add", "7ad67681-f972-49f4-a695-2c0b20e14b9a"), "No account found"),
        (("add", "Mina"), "not an email address or a user id"),
        ((), "usage"),
    ):
        code, message = set_moderator(database_url, *arguments)
        assert code != 0 and words in message, message
    nowhere = "postgresql://postgres:postgres@localhost:1/postgres"
    code, message = set_moderator(nowhere, "list")
    assert code != 0 and "The database didn't answer" in message


# ---------- the API ----------


def test_from_report_to_restore(api):
    author, reader, moderator = (api.auth(api.new_user(name)) for name in ("Mina", "Reader", "Mod"))
    client = api.client
    assert client.get("/community/moderation/me", headers=moderator).json() == {"is_moderator": False}

    post = client.post(
        "/community/posts", headers=author, json={"title": "Buy now", "body": "Cheap", "post_type": "review"}
    ).json()["id"]
    path = f"/community/posts/{post}"
    assert client.get("/me/watch-stats", headers=author).json()["reviews"] == 1
    comment = client.post(f"{path}/comments", headers=reader, json={"body": "No thanks"}).json()["id"]
    assert client.post(f"{path}/report", json={"reason": "spam"}).status_code == 401
    assert client.post(f"{path}/report", headers=author, json={"reason": "spam"}).status_code == 400
    assert client.post(f"{path}/report", headers=reader, json={"reason": "spam", "details": "An ad"}).status_code == 200
    assert client.get("/community/moderation/queue", headers=moderator).status_code == 403

    moderator_id = run(api.database_url, "SELECT id::text FROM profiles WHERE display_name = 'Mod'")[0][0]
    assert set_moderator(api.database_url, "add", moderator_id)[0] == 0
    assert client.get("/community/moderation/me", headers=moderator).json() == {"is_moderator": True}
    (item,) = [i for i in client.get("/community/moderation/queue", headers=moderator).json()["open"] if i["id"] == post]
    assert (item["report_count"], item["reports"][0]["details"]) == (1, "An ad")

    hide = f"/community/moderation/posts/{post}/hidden"
    assert client.put(hide, headers=reader, json={"hidden": True}).status_code == 403
    assert client.put(hide, headers=moderator, json={"hidden": True, "reason": "Advertising"}).status_code == 200
    assert client.get(path).status_code == client.get(path, headers=reader).status_code == 404
    assert client.get(path, headers=author).json()["hidden_reason"] == "Advertising"
    assert client.patch(path, headers=author, json={"title": "Better"}).status_code == 403
    assert client.get("/me/watch-stats", headers=author).json()["reviews"] == 0
    assert post not in client.get("/community/posts?limit=50", headers=author).text
    assert post not in as_role(api.database_url, "anon", "SELECT string_agg(id::text, ',') FROM community_posts")[0][0]
    queue = client.get("/community/moderation/queue", headers=moderator).json()
    assert post not in [i["id"] for i in queue["open"]] and post in [i["id"] for i in queue["hidden"]]

    assert client.put(hide, headers=moderator, json={"hidden": False}).status_code == 200
    assert client.get(path).json()["is_hidden"] is False
    assert [c["id"] for c in client.get(f"{path}/comments").json()] == [comment]

    # Hiding just the comment, then the author of the comment takes it away.
    hide = f"/community/moderation/comments/{comment}/hidden"
    assert client.put(hide, headers=moderator, json={"hidden": True}).status_code == 200
    assert client.get(f"{path}/comments", headers=author).json() == []
    assert client.get(f"{path}/comments", headers=reader).json()[0]["is_hidden"] is True
    assert client.delete(f"/community/comments/{comment}", headers=reader).status_code == 204


def test_reporting_at_the_same_moment_keeps_one_report(api):
    post = write_post(api.database_url, api.new_user("Mina"))
    reader = api.auth(api.new_user("Double clicker"))
    with ThreadPoolExecutor(8) as pool:
        answers = list(
            pool.map(
                lambda _: api.client.post(f"/community/posts/{post}/report", headers=reader, json={"reason": "spam"}),
                range(8),
            )
        )
    assert {answer.status_code for answer in answers} == {200}
    assert run(api.database_url, "SELECT count(*) FROM community_reports WHERE post_id = %s", post) == [(1,)]


def test_account_limits(api):
    from rate_limit import ACCOUNT_LIMITS, LIMITER

    LIMITER.clear()  # the tests before this one count for the same visitor address
    most = {action: limit.count for action, limit in ACCOUNT_LIMITS.items()}
    client = api.client
    author, busy = api.new_user("Mina"), api.auth(api.new_user("Busy"))
    posts = [write_post(api.database_url, author, f"Post {number}") for number in range(most["report"] + 1)]
    first = f"/community/posts/{posts[0]}"

    def refused(answer) -> bool:
        assert int(answer.headers["Retry-After"]) > 0
        assert "Please try again in" in answer.json()["detail"]
        return answer.status_code == 429

    draft = {"title": "Title", "body": "Body", "post_type": "discussion"}
    # Invalid tries don't use up the limit.
    for _ in range(most["post"] + 1):
        assert client.post("/community/posts", headers=busy, json={**draft, "drama_id": 987654321}).status_code == 404
    mine = [client.post("/community/posts", headers=busy, json=draft) for _ in range(most["post"])]
    assert {answer.status_code for answer in mine} == {201}
    assert refused(client.post("/community/posts", headers=busy, json=draft))

    comments = [client.post(f"{first}/comments", headers=busy, json={"body": "Hi"}) for _ in range(most["comment"])]
    assert {answer.status_code for answer in comments} == {201}
    assert refused(client.post(f"{first}/comments", headers=busy, json={"body": "Hi"}))

    for _ in range(3):  # their own post: refused before it counts
        assert client.post(f"/community/posts/{mine[0].json()['id']}/report", headers=busy, json={"reason": "spam"}).status_code == 400
    for post in posts[:-1]:
        assert client.post(f"/community/posts/{post}/report", headers=busy, json={"reason": "spam"}).status_code == 200
    assert refused(client.post(f"/community/posts/{posts[-1]}/report", headers=busy, json={"reason": "spam"}))

    for _ in range(most["like"] // 2):  # like and unlike both count
        assert client.put(f"{first}/like", headers=busy).status_code == 200
        assert client.delete(f"{first}/like", headers=busy).status_code == 200
    assert refused(client.put(f"{first}/like", headers=busy))
    assert refused(client.delete(f"{first}/like", headers=busy))

    # Per account, so somebody else is not affected.
    assert client.put(f"{first}/like", headers=api.auth(api.new_user("Calm"))).status_code == 200
