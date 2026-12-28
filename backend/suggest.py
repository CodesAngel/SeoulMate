"""Suggestions while a visitor types: dramas, actors, directors and writers. No models or database."""

import re
import unicodedata
from collections import defaultdict

ROLES = (("Actor", "Cast"), ("Writer", "screenwriters"), ("Director", "Director"))


def search_text(value) -> str:
    """Lower case, one space between words, no accents or punctuation; other scripts are kept."""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return " ".join(re.findall(r"\w+", text.replace("'", "").replace("’", "")))


class Suggester:
    def __init__(self, dramas, watchers, hidden_titles=frozenset(), nicknames=None):
        """`watchers(drama)`: how popular it is. `hidden_titles` are found last (specials,
        unaired). `nicknames`: well-known other name -> title ("goblin", Korean titles)."""
        known_as = defaultdict(list)
        for nickname, title in (nicknames or {}).items():
            known_as[title].append(search_text(nickname))
        self.dramas = []
        people = defaultdict(lambda: defaultdict(float))
        for drama in dramas:
            popularity = watchers(drama)
            also = [search_text(name) for name in str(drama.get("Also Known As") or "").split(",")]
            korean = [name for name in also if re.search(r"[가-힣]", name)]
            self.dramas.append(
                (drama["Title"] in hidden_titles, -popularity, [search_text(drama["Title"]), *known_as[drama["Title"]], *korean], also, drama)
            )
            for role, field in ROLES:
                for name in str(drama.get(field) or "").split(","):
                    if name.strip() and name.strip() != "N/A":
                        people[name.strip()][role] += popularity + 1
        self.dramas.sort(key=lambda item: item[:2])
        self.people = sorted(
            (
                (-sum(roles.values()), search_text(name), name, max(roles, key=roles.get))
                for name, roles in people.items()
            ),
        )

    @staticmethod
    def _match(typed: str, name: str) -> int | None:
        """0: the name starts with it, 1: a later word does, None: no match."""
        if name.startswith(typed):
            return 0
        return 1 if f" {typed}" in f" {name}" else None

    def suggest(self, query: str, dramas=5, people=4) -> dict:
        typed = search_text(query)
        if not typed:
            return {"dramas": [], "people": []}
        titles = []
        for order, (hidden, _, names, also, drama) in enumerate(self.dramas):
            fit = min((m for name in names if (m := self._match(typed, name)) is not None), default=None)
            # Other names are long lists in many languages: only a clear start counts.
            if fit is None and len(typed) >= 4 and any(name.startswith(typed) for name in also):
                fit = 2
            if fit is not None:
                titles.append((hidden, fit, order, drama))
        found = [
            (fit, order, name, role)
            for order, (_, key, name, role) in enumerate(self.people)
            if (fit := self._match(typed, key)) is not None
        ]
        return {
            "dramas": [drama for *_, drama in sorted(titles, key=lambda item: item[:3])[:dramas]],
            "people": [{"name": name, "role": role} for *_, name, role in sorted(found)[:people]],
        }
