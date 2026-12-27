"""
Personalization evaluation: does a signed-in user's taste move results up?

/recommend personalizes only for the account owner, so this runs the app in-process
(like tests/test_api_guards.py) with a test sign-in instead of calling a server.
Profiles are written to a temporary folder, never to backend/runtime_data.

For each taste profile (three dramas of one genre rated 9/10) and each search that
does not name that genre, it compares the anonymous top 10 with the personalized
top 10 for the same search:
- Moved up: the profile-genre dramas rank higher on average (cases where every or
  no result has the genre can't move, and are counted separately).
- Kept relevant: the share of the personalized top 10 that is also in the anonymous
  top 10 (personalization only reorders, so this should stay at 100%).
- Top-3 share: profile-genre dramas among the first three, anonymous vs personalized.

Score = share of movable cases where the taste moved up.

Run (needs training/faiss_index and training/models):
    python tests/evaluation/evaluate_personalization.py
"""

import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
for path in (PROJECT_ROOT, BACKEND_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

for name, value in {
    "DATABASE_URL": "postgresql+psycopg://placeholder:placeholder@127.0.0.1:1/placeholder",
    "SUPABASE_URL": "https://placeholder.supabase.co",
    "SUPABASE_PUBLISHABLE_KEY": "placeholder",
    "SUPABASE_SECRET_KEY": "placeholder",
}.items():
    os.environ.setdefault(name, value)
os.chdir(BACKEND_DIR)

import user_profile  # noqa: E402

user_profile.DEFAULT_PROFILES_DIR = Path(tempfile.mkdtemp(prefix="seoulmate_eval_profiles_"))

from fastapi import Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app as api  # noqa: E402
from auth import AuthenticatedUser, optional_user, require_user  # noqa: E402


def _user(request: Request):
    value = request.headers.get("x-test-user")
    return AuthenticatedUser(id=uuid.UUID(value), role="authenticated") if value else None


api.app.dependency_overrides[require_user] = _user
api.app.dependency_overrides[optional_user] = _user
client = TestClient(api.app)

PROFILES = {
    "Medical": ["Hospital Playlist", "Doctor Cha", "Good Doctor"],
    "Historical": ["Mr. Queen", "The Red Sleeve", "Moon Embracing the Sun"],
    "Thriller": ["Signal", "Stranger", "Tunnel"],
    "Fantasy": ["Guardian: The Lonely and Great God", "Hotel del Luna", "Alchemy of Souls"],
}
QUERIES = [
    "romantic comedy",
    "healing drama",
    "drama about friendship",
    "office romance",
    "revenge drama",
    "dramas with a strong female lead",
    "sad drama that makes you cry",
    "first love story",
]


def search(query, user_id=None):
    params = {"title": query, "top_n": 10}
    headers = {}
    if user_id:
        params["user_id"] = user_id
        headers["x-test-user"] = user_id
    response = client.get("/recommend", params=params, headers=headers)
    response.raise_for_status()
    return response.json()


def has_genre(result, genre):
    return genre.lower() in str(result.get("Genre", "")).lower()


def mean_rank(results, genre):
    ranks = [i for i, r in enumerate(results) if has_genre(r, genre)]
    return sum(ranks) / len(ranks) if ranks else None


def main():
    cases = []
    for genre, liked in PROFILES.items():
        user_id = str(uuid.uuid4())
        for title in liked:
            response = client.post(
                f"/profile/{user_id}/rate",
                params={"drama_title": title, "rating": 9.0},
                headers={"x-test-user": user_id},
            )
            if response.status_code != 200:
                sys.exit(f"Rating {title!r} failed: {response.status_code} {response.text}")
        for query in QUERIES:
            if genre.lower() in query.lower():
                continue
            anon = search(query).get("recommendations", [])
            data = search(query, user_id)
            mine = data.get("recommendations", [])
            applied = bool((data.get("personalization_info") or {}).get("applied"))
            taste = sum(has_genre(r, genre) for r in anon)
            movable = 0 < taste < len(anon)
            before, after = mean_rank(anon, genre), mean_rank(mine, genre)
            anon_titles = {r["Title"] for r in anon}
            cases.append(
                {
                    "genre": genre,
                    "query": query,
                    "applied": applied,
                    "movable": movable,
                    "moved_up": movable and after is not None and after < before - 1e-9,
                    "kept": sum(r["Title"] in anon_titles for r in mine) / len(mine) if mine else 0.0,
                    "top3_before": sum(has_genre(r, genre) for r in anon[:3]),
                    "top3_after": sum(has_genre(r, genre) for r in mine[:3]),
                }
            )
    for c in cases:
        mark = "↑" if c["moved_up"] else ("·" if not c["movable"] else "✗")
        print(
            f"{mark} {c['genre']:10} {c['query']:34} applied={c['applied']!s:5} "
            f"top3 {c['top3_before']}→{c['top3_after']}  kept {c['kept']:.0%}"
        )
    movable = [c for c in cases if c["movable"]]
    score = sum(c["moved_up"] for c in movable) / len(movable) if movable else 0.0
    applied = sum(c["applied"] for c in cases) / len(cases)
    kept = sum(c["kept"] for c in cases) / len(cases)
    top3_before = sum(c["top3_before"] for c in cases) / (3 * len(cases))
    top3_after = sum(c["top3_after"] for c in cases) / (3 * len(cases))
    print("\n" + "=" * 60)
    print("PERSONALIZATION EVALUATION SUMMARY")
    print("=" * 60)
    print(f"Cases: {len(cases)} ({len(movable)} movable)")
    print(f"Applied: {applied:.1%}")
    print(f"Personalization score (taste moved up): {score:.2%}")
    print(f"Kept relevant (same top 10): {kept:.1%}")
    print(f"Taste share in top 3: {top3_before:.1%} -> {top3_after:.1%}")
    print(json.dumps({"score": score, "applied": applied, "kept": kept,
                      "top3_before": top3_before, "top3_after": top3_after}))


if __name__ == "__main__":
    main()
