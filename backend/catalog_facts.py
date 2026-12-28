"""Facts about a drama that the catalog has but doesn't list as a field of its own:
its writers, what it is adapted from, whether it has ended, and a lead's job told only
in the description (issue #4, items 13, 17 and 18). No models or database.
"""

import csv
import re
from datetime import date, datetime
from pathlib import Path


def split_names(value) -> list[str]:
    return [name.strip() for name in str(value or "").split(",") if name.strip() and name.strip() != "N/A"]


def attach_screenwriters(dramas, csv_paths):
    """Copy the dataset's screenwriters onto the search records, which are built without
    them. Uses the first CSV that exists; matched by poster ID, which is unique."""
    path = next((Path(p) for p in csv_paths if Path(p).is_file()), None)
    if path is None:
        return 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        writers = {
            Path(row["image"].split("?")[0]).stem: ", ".join(split_names(row.get("screenwriters")))
            for row in csv.DictReader(f)
            if row.get("image")
        }
    for drama in dramas:
        drama["screenwriters"] = writers.get(str(drama.get("image_id")), "") or drama.get("screenwriters") or ""
    return sum(bool(drama["screenwriters"]) for drama in dramas)


ORIGIN_TAGS = {
    "adapted from a webtoon": "webtoon",
    "adapted from a manhwa": "manhwa",
    "adapted from a manga": "manga",
    "adapted from a web novel": "web novel",
    "adapted from a novel": "novel",
    "adapted from a short story": "novel",
    "based on a true story": "true story",
}
# The note MyDramaList ends descriptions with: 'Adapted from the webtoon "True Beauty" ...'
ORIGIN_NOTE = re.compile(
    r"\b(?:adapted|based)\s+(?:loosely\s+)?(?:from|on)\s+(?:(?:the|a|an|popular|hit|famous|original|same[\s-]name|naver|kakao|daum|korean|japanese)\s+)*"
    r"(?P<kind>web\s?toon|web\s?comic|manhwa|manga|web\s?novel|novel|true\s+story|true\s+events|real\s+events)\b",
    re.I,
)
ORIGIN_KINDS = {
    "webtoon": "webtoon", "webcomic": "webtoon", "manhwa": "manhwa", "manga": "manga", "webnovel": "web novel",
    "novel": "novel", "truestory": "true story", "trueevents": "true story", "realevents": "true story",
}


def drama_origins(drama) -> frozenset:
    """What the drama is adapted from: "webtoon", "manhwa", "manga", "web novel", "novel", "true story"."""
    tags = {tag.strip().lower() for tag in str(drama.get("keywords") or "").split(",")}
    found = {ORIGIN_TAGS[tag] for tag in tags & ORIGIN_TAGS.keys()}
    for note in ORIGIN_NOTE.finditer(str(drama.get("Description") or "")):
        found.add(ORIGIN_KINDS[re.sub(r"\s+", "", note.group("kind").lower())])
    return frozenset(found)


def has_ended(drama, today: date | None = None) -> bool:
    """Whether the last episode has aired. "Dec 5, 2026 - ?" has no known end yet."""
    aired = str(drama.get("Release Years") or "").strip()
    last = aired.split(" - ")[-1].strip()
    today = today or date.today()
    try:
        return datetime.strptime(last, "%b %d, %Y").date() < today
    except ValueError:
        year = re.search(r"\b(?:19|20)\d{2}\b", last)
        return bool(year) and int(year.group(0)) < today.year


PRONOUNS = {"female": {"she", "her", "hers", "herself"}, "male": {"he", "his", "him", "himself"}}
ADJECTIVES = r"(?:(?!(?:of|by|with|to|for|from|and|or|who|that|son|daughter)\b)[\w'’-]+\s+){0,4}"


def described_with_job(description, job: str, role: str) -> bool:
    """Whether the description gives the job to a woman (role "female") or a man, for
    dramas without a "Judge Female Lead" tag: "a fiery female judge", or "Park Cha Oh
    Reum is a newly appointed judge ... her"."""
    text = str(description or "")
    job = re.escape({"company president (ceo)": "ceo"}.get(job, job))
    words = r"(?:female|woman|lady)" if role == "female" else r"male"
    if re.search(rf"\b{words}\s+(?:\w+\s+)?{job}\b(?!['’])", text, re.I):
        return True
    for told in re.finditer(rf"\bis\s+(?:an?|the)\s+{ADJECTIVES}{job}\b(?!['’])", text, re.I):
        pronoun = re.search(r"\b(?:she|hers?|herself|he|his|him|himself)\b", text[told.end() : told.end() + 200], re.I)
        if pronoun and pronoun.group(0).lower() in PRONOUNS[role]:
            return True
    return False
