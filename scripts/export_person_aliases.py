"""Write frontend-web/src/data/person-aliases.json for the people pages.

Some people are credited under two spellings (Park Seo Joon / Park Seo Jun).
The search already merges them through ACTOR_ALIASES in backend/query_analyzer.py.
This script keeps only the spellings that exist as separate rows in the catalog's
`people` table and maps each one to a single name, so the site shows one page.

Output: {"Park Seo Jun": "Park Seo Joon", ...} (spelling -> page name).
The page name is the spelling with the most credits.

Run after a catalog release:  .venv/Scripts/python.exe scripts/export_person_aliases.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from query_analyzer import ACTOR_ALIASES  # noqa: E402

OUT = ROOT / "frontend-web" / "src" / "data" / "person-aliases.json"
PAGE = 1000


def read_env(path: Path) -> dict[str, str]:
    env = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip().strip('"')
    return env


def fetch(base: str, key: str, path: str) -> list[dict]:
    rows: list[dict] = []
    while True:
        url = f"{base}/rest/v1/{path}&limit={PAGE}&offset={len(rows)}"
        request = urllib.request.Request(url, headers={"apikey": key, "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(request, timeout=60) as response:
            page = json.load(response)
        rows.extend(page)
        if len(page) < PAGE:
            return rows


def name_key(name: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", name.lower()))


def main() -> None:
    env = {**read_env(ROOT / "frontend-web" / ".env.local"), **os.environ}
    base = env["NEXT_PUBLIC_SUPABASE_URL"].rstrip("/")
    key = env["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"]

    people = fetch(base, key, "people?select=id,name&order=id")
    credits = Counter(row["person_id"] for row in fetch(base, key, "drama_credits?select=person_id&order=drama_id,person_id"))
    by_key: dict[str, list[dict]] = {}
    for person in people:
        by_key.setdefault(name_key(person["name"]), []).append(person)

    aliases: dict[str, str] = {}
    for canonical, spellings in ACTOR_ALIASES.items():
        keys = {name_key(canonical), *(name_key(s) for s in spellings)}
        found = [p for k in keys for p in by_key.get(k, [])]
        if len(found) < 2:
            continue
        page_name = max(found, key=lambda p: (credits[p["id"]], p["name"] == canonical))["name"]
        for person in found:
            if person["name"] != page_name:
                aliases[person["name"]] = page_name

    OUT.write_text(json.dumps(dict(sorted(aliases.items())), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(aliases)} spellings -> {len(set(aliases.values()))} pages, written to {OUT.relative_to(ROOT)}")
    for spelling, page_name in sorted(aliases.items()):
        print(f"  {spelling} -> {page_name}")


if __name__ == "__main__":
    main()
