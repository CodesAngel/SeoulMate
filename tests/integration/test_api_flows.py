"""What members and visitors do on the website, through the real routes with real signed tokens."""

import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

# Every other route must refuse a visitor who is not signed in. Add a route here only when it is meant to be public.
PUBLIC_ROUTES = {
    ("get", "/health"),
    ("get", "/community/posts"),
    ("get", "/community/posts/{post_id}"),
    ("get", "/community/posts/{post_id}/comments"),
    ("get", "/community/trending"),
    ("get", "/lists/shared/{share_id}"),
    ("get", "/wrapped/shares/{share_id}"),
}


class Member:
    """One signed-in browser."""

    def __init__(self, api, name="Mina"):
        self.id = api.new_user(name)
        self._client = api.client
        self._headers = api.auth(self.id)

    def __call__(self, method: str, path: str, body=None, expect: int = 200):
        answer = self._client.request(method, path, json=body, headers=self._headers)
        assert answer.status_code == expect, f"{method} {path}: {answer.status_code} {answer.text}"
        return answer.json() if answer.content else None

    def list(self) -> dict[int, dict]:
        return {item["drama"]["drama_id"]: item for item in self("GET", "/me/watchlist")["items"]}


@pytest.fixture
def mina(api):
    return Member(api)


@pytest.fixture
def joon(api):
    return Member(api, "Joon")


@pytest.fixture
def visitor(api):
    """Somebody without an account."""

    def get(path: str, expect: int = 200):
        answer = api.client.get(path)
        assert answer.status_code == expect, answer.text
        return answer.json()

    return get


def write_post(member, **changes) -> dict:
    post = {"post_type": "review", "title": "A quiet drama", "body": "Loved it.", "rating": 8.5, **changes}
    return member("POST", "/community/posts", post, expect=201)


def test_a_member_sees_and_renames_the_profile_made_at_signup(mina):
    assert mina("GET", "/me/profile")["profile"]["display_name"] == "Mina"
    assert mina("PATCH", "/me/profile", {"display_name": "  Mina   Kim "})["profile"]["display_name"] == "Mina Kim"
    assert mina("GET", "/me/profile")["profile"]["display_name"] == "Mina Kim"


def test_a_missing_profile_is_made_on_the_first_visit(api, mina):
    api.sql("DELETE FROM profiles WHERE id = %s", (mina.id,))
    assert mina("GET", "/me/profile")["profile"]["id"] == mina.id


def test_a_drama_is_added_to_the_list_finished_reopened_and_removed(api, mina):
    drama = api.new_drama("Crash Landing", episodes=16)
    path = f"/me/watchlist/{drama}"
    assert mina("PUT", path, {"status": "planned"})["item"]["completed_at"] is None

    finished = mina("PUT", path, {"status": "completed"})["item"]
    assert finished["completed_at"] and finished["episodes_watched"] == 16
    assert mina("GET", "/me/profile")["statistics"]["completed"] == 1

    assert mina("PUT", path, {"status": "watching"})["item"]["completed_at"] is None
    assert mina.list()[drama]["status"] == "watching"

    mina("DELETE", path, expect=204)
    mina("DELETE", path, expect=204)
    assert mina.list() == {}


def test_a_drama_that_does_not_exist_cannot_be_saved(mina):
    mina("PUT", "/me/watchlist/999999", {"status": "planned"}, expect=404)
    mina("PUT", "/me/ratings/999999", {"rating": 8}, expect=404)
    mina("PUT", "/me/notes/999999", {"body": "Hello"}, expect=404)


def test_episode_progress_needs_a_saved_drama_and_stops_at_the_last_episode(api, mina):
    drama = api.new_drama("Signal", episodes=16)
    path = f"/me/watchlist/{drama}/progress"
    mina("PATCH", path, {"episodes_watched": 3}, expect=404)
    mina("PUT", f"/me/watchlist/{drama}", {"status": "watching"})
    assert mina("PATCH", path, {"episodes_watched": 3})["item"]["episodes_watched"] == 3
    assert mina("PATCH", path, {"episodes_watched": 99})["item"]["episodes_watched"] == 16
    assert mina.list()[drama]["episodes_watched"] == 16


def test_a_first_rating_puts_the_drama_on_the_list_as_finished(api, mina):
    drama = api.new_drama("My Mister")
    path = f"/me/ratings/{drama}"
    first = mina("PUT", path, {"rating": 9})
    assert first["added_to_watchlist"] and first["watchlist_item"]["status"] == "completed"
    assert first["watchlist_item"]["completed_at"] is None  # nobody knows when it was watched

    second = mina("PUT", path, {"rating": 9.5})
    assert not second["added_to_watchlist"]
    assert [item["rating"] for item in mina("GET", "/me/ratings")["items"]] == [9.5]
    assert mina("GET", "/me/profile")["statistics"]["average_rating"] == 9.5

    mina("PUT", path, {"rating": 11}, expect=422)
    mina("DELETE", path, expect=204)
    assert mina("GET", "/me/ratings")["items"] == []
    assert drama in mina.list()


def test_a_rating_does_not_change_a_chosen_status(api, mina):
    drama = api.new_drama("Dropped halfway")
    mina("PUT", f"/me/watchlist/{drama}", {"status": "dropped"})
    assert mina("PUT", f"/me/ratings/{drama}", {"rating": 4})["watchlist_item"]["status"] == "dropped"


def test_signing_in_merges_the_guest_list_without_overwriting(api, mina):
    saved, new, done = (api.new_drama(title) for title in ("Saved", "New", "Done"))
    mina("PUT", f"/me/watchlist/{saved}", {"status": "watching"})
    items = [
        {"drama_id": saved, "status": "planned"},
        {"drama_id": new, "status": "planned"},
        {"drama_id": done, "status": "completed"},
    ]
    for _ in range(2):  # merging twice changes nothing
        mina("POST", "/me/watchlist/merge", {"items": items})
        found = mina.list()
        assert {key: item["status"] for key, item in found.items()} == {
            saved: "watching", new: "planned", done: "completed",
        }
        assert found[done]["completed_at"]


def test_merging_a_list_with_an_unknown_drama_saves_nothing(api, mina):
    items = [{"drama_id": api.new_drama("Known")}, {"drama_id": 999999}]
    assert "999999" in mina("POST", "/me/watchlist/merge", {"items": items}, expect=400)["detail"]
    assert mina.list() == {}


def test_a_note_is_private_and_an_empty_one_is_deleted(api, mina, joon):
    path = f"/me/notes/{api.new_drama('Noted')}"
    assert mina("GET", path) == {"body": ""}
    mina("PUT", path, {"body": "  Watch with mum 🍿 "})
    mina("PUT", path, {"body": "Watched with mum 🍿"})
    assert mina("GET", path) == {"body": "Watched with mum 🍿"}
    assert joon("GET", path) == {"body": ""}
    mina("PUT", path, {"body": "🍿" * 1000})  # the API and the database count the same characters
    mina("PUT", path, {"body": "🍿" * 1001}, expect=422)
    mina("PUT", path, {"body": "   "})
    assert api.sql("SELECT count(*) FROM drama_notes WHERE user_id = %s", (mina.id,)) == [(0,)]


def test_a_shared_list_is_public_until_the_member_stops_sharing(api, mina, visitor):
    planned, dropped = api.new_drama("Planned"), api.new_drama("Dropped")
    mina("PUT", f"/me/watchlist/{planned}", {"status": "planned"})
    mina("PUT", f"/me/watchlist/{dropped}", {"status": "dropped"})
    assert mina("GET", "/me/list-share") == {"share": None}

    share = mina("POST", "/me/list-share", {"show_name": True})["share"]
    page = visitor(f"/lists/shared/{share['id']}")
    assert page["name"] == "Mina"
    shown = {status: [drama["drama_id"] for drama in dramas] for status, dramas in page["lists"].items()}
    assert shown == {"watching": [], "planned": [planned], "completed": []}

    # The same link, now without the name.
    assert mina("POST", "/me/list-share", {"show_name": False})["share"]["id"] == share["id"]
    assert visitor(f"/lists/shared/{share['id']}")["name"] is None

    mina("DELETE", "/me/list-share", expect=204)
    visitor(f"/lists/shared/{share['id']}", expect=404)
    visitor("/lists/shared/not-an-id", expect=404)


def test_watch_stats_count_hours_and_the_top_genre(api, mina):
    for title in ("One", "Two"):
        drama = api.new_drama(title, episodes=10, genres=("Drama", "Romance"), duration="1 hr. 30 min.")
        mina("PUT", f"/me/watchlist/{drama}", {"status": "completed"})
    stats = mina("GET", "/me/watch-stats")
    assert (stats["finished"], stats["hours"]) == (2, 30)
    assert stats["top_genre"] == {"name": "Romance", "count": 2}


def test_wrapped_unlocks_after_three_dramas_and_its_share_is_a_snapshot(api, mina, visitor):
    def finish(title):
        drama = api.new_drama(title, episodes=12, genres=("Romance",))
        mina("PUT", f"/me/watchlist/{drama}", {"status": "completed"})

    finish("First")
    finish("Second")
    year = mina("GET", "/me/wrapped")["year"]
    mina("POST", "/me/wrapped/share", {"year": year}, expect=400)
    finish("Third")

    share = mina("POST", "/me/wrapped/share", {"year": year})["share"]
    stats = visitor(f"/wrapped/shares/{share['id']}")["stats"]
    assert stats["display_name"] == "Mina"
    assert stats["totals"] == {"dramas": 3, "episodes": 36, "hours": 36}
    assert stats["fan_type"]["name"] == "The Romantic"

    finish("Fourth")
    assert visitor(f"/wrapped/shares/{share['id']}")["stats"]["totals"]["dramas"] == 3
    again = mina("POST", "/me/wrapped/share", {"year": year, "show_name": False})["share"]
    assert again["id"] == share["id"]
    stats = visitor(f"/wrapped/shares/{share['id']}")["stats"]
    assert (stats["display_name"], stats["totals"]["dramas"]) == (None, 4)

    mina("DELETE", f"/me/wrapped/share?year={year}", expect=204)
    visitor(f"/wrapped/shares/{share['id']}", expect=404)


def test_a_post_is_published_edited_and_deleted_with_everything_on_it(api, mina, joon, visitor):
    drama = api.new_drama("Reviewed")
    path = f"/community/posts/{write_post(mina, drama_id=drama)['id']}"
    joon("POST", f"{path}/comments", {"body": "Same here"}, expect=201)
    joon("PUT", f"{path}/like")

    seen = visitor(path)
    assert (seen["author"]["display_name"], seen["drama"]["title"], seen["rating"]) == ("Mina", "Reviewed", 8.5)
    assert (seen["like_count"], seen["comment_count"], seen["is_author"]) == (1, 1, False)

    edited = mina("PATCH", path, {"title": "A quiet, long drama", "contains_spoilers": True})
    assert edited["title"] == "A quiet, long drama" and edited["body"] == "Loved it."
    assert edited["updated_at"] > edited["created_at"]

    mina("DELETE", path, expect=204)
    visitor(path, expect=404)
    post_id = path.rsplit("/", 1)[1]
    for table in ("community_comments", "community_reactions"):
        assert api.sql(f"SELECT count(*) FROM {table} WHERE post_id = %s", (post_id,)) == [(0,)]


def test_a_comment_is_added_edited_and_deleted(mina, joon, visitor):
    post = write_post(mina)["id"]
    comment = joon("POST", f"/community/posts/{post}/comments", {"body": "First!"}, expect=201)
    mina("POST", f"/community/posts/{post}/comments", {"body": "Thanks"}, expect=201)
    joon("PATCH", f"/community/comments/{comment['id']}", {"body": "I agree"})

    comments = visitor(f"/community/posts/{post}/comments")
    assert [(c["author"]["display_name"], c["body"]) for c in comments] == [("Joon", "I agree"), ("Mina", "Thanks")]
    joon("DELETE", f"/community/comments/{comment['id']}", expect=204)
    assert visitor(f"/community/posts/{post}")["comment_count"] == 1


def test_a_like_counts_once_and_can_be_taken_back(mina, joon):
    path = f"/community/posts/{write_post(mina)['id']}"
    assert joon("PUT", f"{path}/like")["like_count"] == 1
    assert joon("PUT", f"{path}/like")["like_count"] == 1
    assert joon("GET", path)["is_liked_by_me"] and not mina("GET", path)["is_liked_by_me"]
    assert joon("DELETE", f"{path}/like")["like_count"] == 0
    assert joon("DELETE", f"{path}/like")["like_count"] == 0


def test_searching_posts_ignores_case_and_takes_wildcards_literally(mina, visitor):
    exact = write_post(mina, title="100% TEARS")["id"]
    other = write_post(mina, title="100 tears")["id"]
    found = {post["id"] for post in visitor("/community/posts?search=100%25%20tears&limit=50")["posts"]}
    assert exact in found and other not in found


def test_another_member_cannot_edit_or_delete_a_post_or_comment(mina, joon, visitor):
    post = f"/community/posts/{write_post(mina)['id']}"
    comment = f"/community/comments/{mina('POST', f'{post}/comments', {'body': 'Mine'}, expect=201)['id']}"
    for path in (post, comment):
        joon("PATCH", path, {"body": "Changed"}, expect=403)
        joon("DELETE", path, expect=403)
    assert visitor(post)["body"] == "Loved it."
    assert visitor(f"{post}/comments")[0]["body"] == "Mine"


def test_members_only_see_their_own_library(api, mina, joon):
    drama = api.new_drama("Secret")
    mina("PUT", f"/me/ratings/{drama}", {"rating": 7})
    joon("DELETE", f"/me/watchlist/{drama}", expect=204)
    joon("DELETE", f"/me/ratings/{drama}", expect=204)
    assert joon.list() == {} and joon("GET", "/me/ratings")["items"] == []
    assert drama in mina.list() and len(mina("GET", "/me/ratings")["items"]) == 1


@pytest.mark.parametrize("value", ["a NUL \x00 character", "a number that is too big"])
def test_a_value_the_database_cannot_hold_is_the_senders_mistake(api, mina, value):
    drama = api.new_drama("Odd input")
    if "NUL" in value:
        mina("PUT", f"/me/notes/{drama}", {"body": value}, expect=422)
        mina("PATCH", "/me/profile", {"display_name": value}, expect=422)
        write = {"post_type": "discussion", "title": value, "body": "Text"}
        mina("POST", "/community/posts", write, expect=422)
        assert api.client.get("/community/posts", params={"search": value}).status_code == 422
    else:
        mina("PUT", f"/me/notes/{10**20}", {"body": "Text"}, expect=422)
        mina("GET", f"/community/posts?page={10**20}", expect=422)
    assert mina("GET", "/me/profile")["profile"]["display_name"] == "Mina"


def bad_tokens(api, user_id: str) -> dict[str, str]:
    now = int(time.time())
    another_project = ec.generate_private_key(ec.SECP256R1())
    headers = {
        "expired": api.auth(user_id, exp=now - 60),
        "from another issuer": api.auth(user_id, iss="https://example.com/auth/v1"),
        "for another audience": api.auth(user_id, aud="anon"),
        "signed with another key": api.auth(user_id, key=another_project),
        "for a role that is not a member": api.auth(user_id, role="service_role"),
        "without a user": api.auth("nobody"),
    }
    tokens = {name: header["Authorization"].removeprefix("Bearer ") for name, header in headers.items()}
    claims = jwt.decode(
        api.auth(user_id)["Authorization"].removeprefix("Bearer "), options={"verify_signature": False}
    )
    head, body, signature = api.auth(user_id)["Authorization"].removeprefix("Bearer ").split(".")
    return {
        **tokens,
        "not signed at all": jwt.encode(claims, None, algorithm="none"),
        "signed with a shared secret": jwt.encode(claims, "x" * 32, algorithm="HS256"),
        "without its signature": f"{head}.{body}.",
        "garbage": "garbage",
        "empty": "",
    }


def test_a_bad_token_is_refused_and_counts_as_a_visitor_on_public_pages(api, mina):
    post = write_post(mina)["id"]
    for kind, token in bad_tokens(api, mina.id).items():
        headers = {"Authorization": f"Bearer {token}"}
        answer = api.client.get("/me/profile", headers=headers)
        assert answer.status_code == 401, f"a token {kind} was accepted"
        assert answer.headers["www-authenticate"] == "Bearer"
        answer = api.client.get(f"/community/posts/{post}", headers=headers)
        assert answer.status_code == 200 and not answer.json()["is_author"], kind


def test_a_visitor_without_an_account_can_only_use_the_public_routes(api):
    routes = {
        (method, path) for path, methods in api.client.app.openapi()["paths"].items() for method in methods
    }
    assert PUBLIC_ROUTES <= routes, "a public route was renamed or removed: update PUBLIC_ROUTES"
    assert len(routes) > len(PUBLIC_ROUTES) + 15  # the private ones are really in this list
    for method, path in sorted(routes - PUBLIC_ROUTES):
        filled = path.replace("{drama_id}", "1").replace("{", "").replace("}", "")
        for name in ("post_id", "comment_id"):
            filled = filled.replace(name, str(uuid.uuid4()))
        answer = api.client.request(method, filled)
        assert answer.status_code == 401, f"{method.upper()} {path} answers {answer.status_code} without signing in"


def test_a_read_leaves_no_transaction_open_and_a_write_still_uses_one(api):
    from fastapi import Depends
    from sqlalchemy import text

    from database.request_session import get_db

    # In a transaction the start time stays the same; without one every statement has its own.
    def same_time(db=Depends(get_db)):
        times = [db.scalar(text("SELECT now()::text")) for _ in range(2)]
        return times[0] == times[1]

    api.client.app.get("/test/transaction")(same_time)
    api.client.app.post("/test/transaction")(same_time)
    for _ in range(2):  # the same pooled connection goes back and forth between the two
        assert api.client.get("/test/transaction").json() is False
        assert api.client.post("/test/transaction").json() is True


def test_a_deleted_account_with_a_valid_sign_in_gets_401(api):
    user, drama = api.new_user(), api.new_drama("Goblin")
    api.sql("DELETE FROM auth.users WHERE id = %s", (user,))
    post = {"post_type": "discussion", "title": "Hi", "body": "Hello"}
    headers = api.auth(user)
    assert api.client.post("/community/posts", json=post, headers=headers).status_code == 401
    assert api.client.put(f"/me/watchlist/{drama}", json={"status": "planned"}, headers=headers).status_code == 401
    assert api.client.put(f"/me/notes/{drama}", json={"body": "note"}, headers=headers).status_code == 401
    assert api.client.get("/me/profile", headers=headers).status_code == 401


def test_half_an_emoji_in_a_note_is_a_422(api):
    user, drama = api.new_user(), api.new_drama("Signal")
    answer = api.client.put(
        f"/me/notes/{drama}", content=b'{"body": "\\ud83d"}',
        headers={**api.auth(user), "Content-Type": "application/json"},
    )
    assert answer.status_code == 422
