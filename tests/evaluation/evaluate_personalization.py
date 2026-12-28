"""
Personalization evaluation: does a signed-in user's taste move results up?

/recommend personalizes only for the account owner, so this runs the app in-process
(like tests/test_api_guards.py) with a test sign-in instead of calling a server.
Profiles are written to a temporary folder, never to backend/runtime_data.

For each taste profile (three dramas of one genre rated 9/10) and each search that
does not name that genre, it compares the anonymous results with the personalized top 10
for the same search:
- Taste score: profile-genre dramas in the top 10, each weighted 1 / (rank + 1); the
  three rated dramas don't count (showing them again isn't a win).
- Moved up: the personalized taste score is higher than the anonymous one. Only cases
  that can move count: the anonymous top 20 has a profile-genre drama and the anonymous
  top 10 isn't all profile-genre.
- Changed: share of the personalized top 10 not in the anonymous top 10 (the cost:
  how much a taste may replace what the search found).
- Kept: share of the personalized top 10 that is in the anonymous top 20.
- Top-3 share: profile-genre dramas (not already rated) among the first three.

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
    "slice of life drama",
    "love story with a happy ending",
    "dramas about growing up",
    "workplace drama",
    "healing drama",
    "drama about friendship",
    "office romance",
    "revenge drama",
    "dramas with a strong female lead",
    "sad drama that makes you cry",
    "first love story",
]


def search(query, user_id=None, top_n=10):
    params = {"title": query, "top_n": top_n}
    headers = {}
    if user_id:
        params["user_id"] = user_id
        headers["x-test-user"] = user_id
    response = client.get("/recommend", params=params, headers=headers)
    response.raise_for_status()
    return response.json()


def has_genre(result, genre):
    return genre.lower() in [g.strip().lower() for g in str(result.get("Genre", "")).split(",")]


def taste_score(results, genre, rated=()):
    """Dramas the user already rated don't count: recommending them again isn't a win."""
    return sum(
        1.0 / (rank + 1)
        for rank, r in enumerate(results[:10])
        if has_genre(r, genre) and r["Title"] not in rated
    )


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
            pool = search(query, top_n=20).get("recommendations", [])
            anon = pool[:10]
            data = search(query, user_id)
            mine = data.get("recommendations", [])
            applied = bool((data.get("personalization_info") or {}).get("applied"))
            movable = any(has_genre(r, genre) for r in pool) and not all(
                has_genre(r, genre) for r in anon
            )
            before, after = taste_score(anon, genre, liked), taste_score(mine, genre, liked)
            anon_titles = {r["Title"] for r in anon}
            pool_titles = {r["Title"] for r in pool}
            cases.append(
                {
                    "genre": genre,
                    "query": query,
                    "applied": applied,
                    "movable": movable,
                    "moved_up": movable and after > before + 1e-9,
                    "changed": sum(r["Title"] not in anon_titles for r in mine) / len(mine) if mine else 0.0,
                    "kept": sum(r["Title"] in pool_titles for r in mine) / len(mine) if mine else 0.0,
                    "seen_shown": sum(r["Title"] in liked for r in mine),
                    "seen_anon": sum(r["Title"] in liked for r in anon),
                    "top3_before": sum(has_genre(r, genre) and r["Title"] not in liked for r in anon[:3]),
                    "top3_after": sum(has_genre(r, genre) and r["Title"] not in liked for r in mine[:3]),
                }
            )
    for c in cases:
        mark = "↑" if c["moved_up"] else ("·" if not c["movable"] else "✗")
        print(
            f"{mark} {c['genre']:10} {c['query']:34} applied={c['applied']!s:5} "
            f"top3 {c['top3_before']}→{c['top3_after']}  changed {c['changed']:.0%}  kept {c['kept']:.0%}"
        )
    movable = [c for c in cases if c["movable"]]
    score = sum(c["moved_up"] for c in movable) / len(movable) if movable else 0.0
    applied = sum(c["applied"] for c in cases) / len(cases)
    kept = sum(c["kept"] for c in cases) / len(cases)
    changed = sum(c["changed"] for c in cases) / len(cases)
    top3_before = sum(c["top3_before"] for c in cases) / (3 * len(cases))
    top3_after = sum(c["top3_after"] for c in cases) / (3 * len(cases))
    print("\n" + "=" * 60)
    print("PERSONALIZATION EVALUATION SUMMARY")
    print("=" * 60)
    print(f"Cases: {len(cases)} ({len(movable)} movable)")
    print(f"Applied: {applied:.1%}")
    print(f"Personalization score (taste moved up): {score:.2%}")
    print(f"Changed (new to the top 10): {changed:.1%}")
    print(f"Kept (from the anonymous top 20): {kept:.1%}")
    print(f"Taste share in top 3: {top3_before:.1%} -> {top3_after:.1%}")
    print(
        "Already-rated dramas in the top 10: "
        f"{sum(c['seen_anon'] for c in cases)} anonymous -> {sum(c['seen_shown'] for c in cases)} personalized"
    )
    print(json.dumps({"score": score, "applied": applied, "kept": kept, "changed": changed,
                      "top3_before": top3_before, "top3_after": top3_after}))


if __name__ == "__main__":
    main()
