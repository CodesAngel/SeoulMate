"""Two identical requests at the same moment (a double click, two tabs): no error, and one row."""

import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest


def send_twice_at_once(api, table: str, request) -> list:
    """Send a request twice, so that both find no row yet and then both insert one.

    A lock that allows reading but not writing holds both at their INSERT, so this doesn't depend on luck.
    """
    with ThreadPoolExecutor(2) as threads:
        with psycopg.connect(api.database_url) as gate:
            gate.execute(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE")
            answers = [threads.submit(request) for _ in range(2)]
            waiting, give_up = 0, time.monotonic() + 2  # below the API's lock timeout of 3 s
            while waiting < 2 and time.monotonic() < give_up:
                time.sleep(0.01)
                [waiting] = gate.execute(
                    "SELECT count(*) FROM pg_locks WHERE relation = %s::regclass AND NOT granted", (table,)
                ).fetchone()
            gate.rollback()
        answers = [answer.result() for answer in answers]
    assert waiting == 2, f"only {waiting} of the 2 requests reached the INSERT"
    return answers


@pytest.mark.parametrize(
    ("table", "method", "path", "body"),
    [
        ("community_reactions", "PUT", "/community/posts/{post}/like", None),
        ("ratings", "PUT", "/me/ratings/{drama}", {"rating": 8}),
        ("watchlist_items", "PUT", "/me/watchlist/{drama}", {"status": "planned"}),
        ("watchlist_items", "POST", "/me/watchlist/merge", {"items": [{"drama_id": "{drama}"}]}),
        ("drama_notes", "PUT", "/me/notes/{drama}", {"body": "A note"}),
        ("list_shares", "POST", "/me/list-share", {"show_name": True}),
        ("wrapped_shares", "POST", "/me/wrapped/share", {"year": "{year}"}),
        ("profiles", "GET", "/me/profile", None),
    ],
    ids=["like", "first rating", "save", "merge", "note", "list share", "Wrapped share", "missing profile"],
)
def test_a_double_submit_gives_no_error_and_one_row(api, table, method, path, body):
    user = api.new_user()
    headers = api.auth(user)
    drama = api.new_drama("Twice")
    if table == "community_reactions":
        post = {"post_type": "discussion", "title": "Title", "body": "Text"}
        path = path.format(post=api.client.post("/community/posts", json=post, headers=headers).json()["id"])
    if table == "wrapped_shares":
        for title in "abc":
            api.client.put(f"/me/watchlist/{api.new_drama(title)}", json={"status": "completed"}, headers=headers)
        body = {"year": api.client.get("/me/wrapped", headers=headers).json()["year"]}
    if table == "profiles":
        api.sql("DELETE FROM profiles WHERE id = %s", (user,))
    if body and "items" in body:
        body = {"items": [{"drama_id": drama}]}
    path = path.format(drama=drama)

    answers = send_twice_at_once(api, table, lambda: api.client.request(method, path, json=body, headers=headers))

    assert [answer.status_code for answer in answers] == [200, 200], [answer.text for answer in answers]
    owner = "id" if table == "profiles" else "user_id"
    assert api.sql(f"SELECT count(*) FROM {table} WHERE {owner} = %s", (user,)) == [(1,)]
    if table.endswith("_shares"):  # both tabs show the link that works
        ids = {answer.json()["share"]["id"] for answer in answers}
        assert ids == {str(found) for (found,) in api.sql(f"SELECT id FROM {table} WHERE user_id = %s", (user,))}
