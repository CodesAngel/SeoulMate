"""Write backend/ranking/config/actor_namesakes.json and writer_namesakes.json: actors, and
writers, who share a name.

The catalog has names only, so "Kim Ji Hoon" is three people. Their MyDramaList pages
have different addresses (/people/1270-kim-ji-hoon, /people/10659-kim-ji-hoon), and the
saved drama pages link to them. For each shared name the best-known person (most
watchers over their dramas) is the one a search means. The others' dramas are
  "left_out"  when that person is far less known (under 20% of the watchers), or
  "after"     when both are well known (two Kim Jae Wons): listed after the first one's.

Run after a catalog release, where the scraper's pages are:
  python scripts/find_namesakes.py [--html scrapers/DramaList_Scrapper/output/dramas_html]
"""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "backend" / "ranking" / "config"
ROLES = {"actor": "actors", "writer": "screenwriters"}  # file -> dataset column
FAR_LESS_KNOWN = 0.2
COMMENT = (
    "People who share a name, from the person links on the saved MyDramaList pages. Written by "
    "scripts/find_namesakes.py. left_out: dramas of a much less known namesake. after: dramas of "
    "one about as well known, listed after the first person's."
)


def people_on_page(page: Path):
    """(person ID, name) for every person linked on a drama page."""
    from lxml import html  # only the scraper needs it

    doc = html.fromstring(page.read_bytes().decode("utf-8", "replace"))
    for link in doc.xpath("//a[contains(@href,'/people/')]"):
        name = link.text_content().strip()
        if name:
            yield link.get("href").rstrip("/").split("/")[-1].split("-")[0], name


def find_namesakes(dramas):
    """`dramas`: (title, watchers, {person ID: name}) for the credited cast."""
    credits = defaultdict(lambda: defaultdict(dict))
    for title, watchers, cast in dramas:
        for person, name in cast.items():
            credits[name][person][title] = watchers
    namesakes = {}
    for name, people in sorted(credits.items()):
        ranked = sorted(people.values(), key=lambda titles: -sum(titles.values()))
        first, others = ranked[0], ranked[1:]
        entry = {"left_out": set(), "after": set()}
        for titles in others:
            known = sum(titles.values()) >= FAR_LESS_KNOWN * sum(first.values())
            entry["after" if known else "left_out"] |= titles.keys() - first.keys()
        entry["left_out"] -= entry["after"]
        entry = {key: sorted(titles) for key, titles in entry.items() if titles}
        if entry:
            namesakes[name] = entry
    return namesakes


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--html", type=Path, default=ROOT / "scrapers/DramaList_Scrapper/output/dramas_html")
    parser.add_argument("--data", type=Path, default=ROOT / "data/final/kdrama_dataset.csv")
    args = parser.parse_args()

    dramas, missing = {role: [] for role in ROLES}, 0
    with open(args.data, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            page = args.html / f"{row['url'].rstrip('/').split('/')[-1]}.html"
            if not page.is_file():
                missing += 1
                continue
            linked = list(people_on_page(page))
            for role, column in ROLES.items():
                credited = {name.strip() for name in row[column].split(",")}
                people = {person: name for person, name in linked if name in credited}
                dramas[role].append((row["title"].strip(), float(row["watchers"] or 0), people))
    if missing > len(dramas["actor"]) * 0.05:
        raise SystemExit(f"{missing} drama pages are missing from {args.html}; nothing written.")
    for role, credited in dramas.items():
        namesakes = find_namesakes(credited)
        out = CONFIG / f"{role}_namesakes.json"
        out.write_text(
            json.dumps({"_comment": COMMENT, **namesakes}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        print(f"{len(namesakes)} shared {role} names from {len(credited)} pages ({missing} missing) -> {out}")


if __name__ == "__main__":
    main()
