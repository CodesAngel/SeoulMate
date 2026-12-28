"""Actors like another actor. No models or database."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from similar_people import SimilarActors


def build():
    dramas = {}
    credits = []

    def add(actor, title, kind, year, position=0):
        drama = dramas.setdefault(title, {"Title": title, "kind": kind, "year": year})
        credits.append((actor, drama, position))

    for n in range(3):
        add("Rom A", f"love a{n}", "romance", 2020 + n)
        add("Rom B", f"love b{n}", "romance", 2020 + n)
        add("Old Rom", f"love old{n}", "romance", 1995 + n)
        add("Crime C", f"case c{n}", "crime", 2020 + n)
        add("Extra", f"love a{n}", "romance", 2020 + n, position=4)
    # A co-star of Rom A in one drama, but otherwise in crime
    add("Crime C", "love a0", "romance", 2020, position=1)
    add("One Credit", "love b0", "romance", 2020, position=3)
    return SimilarActors(credits, lambda d: {d["kind"]}, lambda d: 1000, lambda d: d["year"])


def names(actor):
    return [name for name, _ in build().similar(actor)]


def test_same_kind_and_same_years_come_first():
    assert names("Rom A")[:2] == ["Rom B", "Old Rom"]


def test_a_shared_drama_alone_does_not_make_two_actors_alike():
    assert "Crime C" not in names("Rom A")


def test_only_actors_with_leads_are_suggested_and_only_for_known_ones():
    assert "Extra" not in names("Rom B")
    assert names("One Credit") == [] and names("Nobody") == []


def test_their_best_known_drama_comes_along():
    assert build().similar("Rom A")[0][1]["Title"].startswith("love b")
