"""What a search wants, leaves out, and who directs it (issue #4, items 5, 7 and 8). No models or database."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from query_parts import DirectorFinder, plain_twist, split_exclusions, twist_splits


@pytest.mark.parametrize(
    "query, wanted, excluded",
    [
        ("romance without love triangle", "romance", [("love triangle", True)]),
        ("drama without a love triangle or amnesia", "drama", [("love triangle", True), ("amnesia", True)]),
        ("not sad romance", "romance", [("sad", False)]),
        ("romance with no sad ending", "romance", [("sad ending", False)]),
        ("not too dark, but funny", "funny", [("dark", False)]),
        ("historical but not sad", "historical", [("sad", False)]),
        ("thriller not on netflix", "thriller", [("netflix", False)]),
        ("romance", "romance", []),
        ("no more than 16 episodes", "no more than 16 episodes", []),
        ("not yet aired", "not yet aired", []),
        ("another notable story", "another notable story", []),
    ],
)
def test_split_exclusions(query, wanted, excluded):
    assert split_exclusions(query) == (wanted, excluded)


def test_twist_splits():
    assert twist_splits("Goblin but funny") == [("Goblin", "funny")]
    assert twist_splits("Thirty but Seventeen but sad")[0] == ("Thirty but Seventeen", "sad")
    assert twist_splits("Signal without horror") == [("Signal", "without horror")]
    assert twist_splits("What's Wrong with Secretary Kim") == []


@pytest.mark.parametrize(
    "twist, words",
    [
        ("happier", "not sad"),
        ("more romantic", "romance"),
        ("with more romance", "romance"),
        ("less sad", "not sad"),
        ("set in high school", "high school"),
        ("without horror", "without horror"),
    ],
)
def test_plain_twist(twist, words):
    assert plain_twist(twist) == words


@pytest.mark.parametrize(
    "query, found",
    [
        ("director Shin Won Ho", ("Shin Won Ho", "")),
        ("directed by Kim Won-Seok", ("Kim Won Suk", "")),
        ("Shin Won Ho director romance", ("Shin Won Ho", "romance")),
        ("kim won suk dramas", ("Kim Won Suk", "dramas")),
        ("Shin Won Ho", (None, "Shin Won Ho")),  # an actor's name too
        ("kim won suk romance", (None, "kim won suk romance")),
        ("a drama about a director", (None, "a drama about a director")),
    ],
)
def test_directors(query, found):
    finder = DirectorFinder({"Shin Won Ho", "Kim Won Suk"}, ["Shin Won Ho", "Lee Min Ho"])
    assert finder.find(query, {"dramas"}) == found
