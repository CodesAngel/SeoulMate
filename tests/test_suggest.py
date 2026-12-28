"""Suggestions while typing. No models or database."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from suggest import Suggester

DRAMAS = [
    {"Title": "My Mister", "Cast": "IU, Lee Sun Kyun", "screenwriters": "Park Hae Young", "w": 90},
    {"Title": "Oh My Ghost", "Cast": "Park Bo Young, Jo Jung Suk", "Director": "Yoo Je Won", "w": 110},
    {"Title": "Park's Special", "Cast": "Park Bo Young", "w": 500},
    {"Title": "Guardian: The Lonely and Great God", "Also Known As": "Dokkaebi, 도깨비", "Cast": "Gong Yoo", "w": 300},
]


def suggest(query):
    found = Suggester(DRAMAS, lambda d: d["w"], {"Park's Special"}, {"goblin": DRAMAS[3]["Title"]}).suggest(query)
    return [d["Title"] for d in found["dramas"]], [(p["name"], p["role"]) for p in found["people"]]


def test_a_title_that_starts_with_it_comes_first():
    assert suggest("my")[0] == ["My Mister", "Oh My Ghost"]


def test_people_have_their_main_role_and_specials_come_last():
    assert suggest("park") == (["Park's Special"], [("Park Bo Young", "Actor"), ("Park Hae Young", "Writer")])


def test_other_names_and_scripts():
    assert suggest("goblin")[0] == ["Guardian: The Lonely and Great God"]
    assert suggest("gob")[0] == ["Guardian: The Lonely and Great God"]
    assert suggest("도깨")[0] == ["Guardian: The Lonely and Great God"]
    assert suggest("iu") == ([], [("IU", "Actor")])
    assert suggest("dokkaebi")[0] == ["Guardian: The Lonely and Great God"]


def test_only_from_the_start_of_a_word():
    assert suggest("ister") == ([], [])
    assert suggest("  !") == ([], [])
