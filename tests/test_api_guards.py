"""
Access and input guards on routes defined in backend/app.py.
Imports the full app (loads models and reads poster mappings, about a minute).
Run: .venv/Scripts/python.exe tests/test_api_guards.py  (also works under pytest)
"""

import os
import sys
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
for path in (PROJECT_ROOT, BACKEND_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
os.chdir(BACKEND_DIR)

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

from fastapi import HTTPException, Request
from fastapi.testclient import TestClient

import app as api
from auth import AuthenticatedUser, optional_user, require_user


def _user_from_header(request: Request) -> AuthenticatedUser | None:
    value = request.headers.get("x-test-user")
    return AuthenticatedUser(id=uuid.UUID(value), role="authenticated") if value else None


def fake_require_user(request: Request) -> AuthenticatedUser:
    user = _user_from_header(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


api.app.dependency_overrides[require_user] = fake_require_user
api.app.dependency_overrides[optional_user] = _user_from_header
client = TestClient(api.app)

USER_A = str(uuid.uuid4())
USER_B = str(uuid.uuid4())


def test_profile_routes_need_the_owner():
    routes = [
        ("get", f"/profile/{USER_A}"),
        ("post", f"/profile/{USER_A}/rate?drama_title=Goblin&rating=9"),
        ("delete", f"/profile/{USER_A}"),
    ]
    for method, url in routes:
        assert getattr(client, method)(url).status_code == 401, url
        other = getattr(client, method)(url, headers={"x-test-user": USER_B})
        assert other.status_code == 403, url


def test_public_analytics_routes_are_gone():
    for url in (
        "/analytics/summary",
        "/analytics/search-quality",
        "/analytics/trending-searches",
        "/analytics/popular",
        f"/analytics/user-stats/{USER_A}",
    ):
        assert client.get(url).status_code == 404, url


def test_rating_counts_once_in_the_profile():
    manager = api.get_profile_manager()
    profile_path = Path(manager.get_profile_path(USER_A))
    try:
        url = f"/profile/{USER_A}/rate?drama_title=Crash%20Landing%20on%20You&rating=9"
        assert client.post(url, headers={"x-test-user": USER_A}).status_code == 200
        assert manager.load_profile(USER_A)["statistics"]["total_watched"] == 1
    finally:
        profile_path.unlink(missing_ok=True)


def test_drama_lookup_by_title_and_aired():
    cloy = client.get("/dramas/crash landing on you").json()["drama"]
    assert cloy["Title"] == "Crash Landing on You"
    assert client.get("/dramas/Crash Landing on You", params={"aired": cloy["Release Years"]}).status_code == 200
    assert client.get("/dramas/Crash Landing on You", params={"aired": "1900"}).status_code == 404
    assert client.get("/dramas/no such drama").status_code == 404


def test_search_input_bounds():
    assert client.get("/recommend", params={"title": "romance", "top_n": 0}).status_code == 422
    assert client.get("/recommend", params={"title": "romance", "top_n": 500}).status_code == 422
    assert client.get("/recommend", params={"title": "x" * 201}).status_code == 422
    assert client.get("/recommend", params={"title": "romance", "top_n": 3}).status_code == 200


def test_dot_path_user_id_does_not_personalize():
    """USER_A has a profile; "./<USER_A>" must not reach it without USER_A's token."""
    manager = api.get_profile_manager()
    profile_path = Path(manager.get_profile_path(USER_A))
    manager.save_profile(USER_A, manager._create_new_profile(USER_A))
    try:
        params = {"title": "romance", "top_n": 3}
        own = client.get(
            "/recommend", params={**params, "user_id": USER_A}, headers={"x-test-user": USER_A}
        ).json()
        assert own["personalization"]["applied"], "owner should be personalized"
        sneaky = client.get("/recommend", params={**params, "user_id": f"./{USER_A}"}).json()
        assert not (sneaky.get("personalization") or {}).get("applied")
    finally:
        profile_path.unlink(missing_ok=True)


def test_visitors_without_profile_share_the_cache():
    api._result_cache.clear()
    params = {"title": "healing romance", "top_n": 3, "user_id": "viewer_cachetest0000"}
    client.get("/recommend", params=params)
    assert len(api._result_cache) == 1, "anonymous search should be cached"


def test_interaction_log_bounds():
    base = {"user_id": "viewer_x", "drama_title": "Goblin", "interaction_type": "click"}
    assert client.post("/analytics/interaction", json={**base, "drama_title": "x" * 201}).status_code == 422
    assert client.post("/analytics/interaction", json={**base, "interaction_type": "anything"}).status_code == 422
    assert client.post("/analytics/interaction", json={**base, "user_id": "u" * 65}).status_code == 422
    assert client.post("/analytics/interaction", json={**base, "position": -1}).status_code == 422


def test_cache_survives_missing_keys():
    api._result_cache.clear()
    assert api.get_cached_result("missing") is None
    api._result_cache["old"] = ({}, 0)  # expired
    assert api.get_cached_result("old") is None
    assert api.get_cached_result("old") is None


if __name__ == "__main__":
    tests = [obj for name, obj in list(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
        print(f"ok  {test.__name__}")
    print(f"\nAll {len(tests)} API guard tests passed.")
