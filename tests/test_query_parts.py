"""What a search wants, leaves out, and who directs it (issue #4, items 5, 7, 8, 13 and 15). No models or database."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from query_parts import WRITER_CUE, WRITER_OF, DirectorFinder, lead_job, plain_twist, seen_title, split_exclusions, twist_splits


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
        ("romance no historical no fantasy", "romance", [("historical", False), ("fantasy", False)]),
        ("i hate love triangles", "", [("love triangles", False)]),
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


@pytest.mark.parametrize(
    "query, found",
    [
        ("dramas by kim eun sook", ("Kim Eun Sook", "dramas")),
        ("romance written by Kim Eun Sook", ("Kim Eun Sook", "romance")),
        ("screenwriter Kim Eun-Sook", ("Kim Eun Sook", "")),
        ("Kim Eun Sook 2016", ("Kim Eun Sook", "2016")),
        ("Kim Eun Sook horror", ("Kim Eun Sook", "horror")),
        # Far better known for writing than the actor of that name
        ("Park Ji Eun dramas", ("Park Ji Eun", "dramas")),
        # Better known for acting, unless the search says "writer"
        ("Kim Ji Soo", (None, "Kim Ji Soo")),
        ("dramas by Kim Ji Soo", (None, "dramas by Kim Ji Soo")),
        ("writer Kim Ji Soo", ("Kim Ji Soo", "")),
        ("romance with a writer", (None, "romance with a writer")),
    ],
)
def test_writers(query, found):
    writers = {"Kim Eun Sook": 12, "Park Ji Eun": 6, "Kim Ji Soo": 5}
    actors = {"Park Ji Eun": 1, "Kim Ji Soo": 10}
    finder = DirectorFinder(writers, actors, cue=WRITER_CUE, names_stand_alone=True)
    assert finder.find(query, {"dramas"}) == found


@pytest.mark.parametrize(
    "query, title",
    [("writer of Goblin", "Goblin"), ("who wrote Signal?", "Signal"), ("same writer as My Mister", "My Mister")],
)
def test_writer_of(query, title):
    assert WRITER_OF.search(query).group("title") == title


TITLES = {"goblin": "Goblin", "signal": "Signal", "crash landing on you": "Crash Landing on You"}


@pytest.mark.parametrize(
    "query, seen",
    [
        ("I just finished Goblin and I'm sad", ("Goblin", "")),
        ("just finished watching Crash Landing on You, what next", ("Crash Landing on You", "")),
        ("I loved Goblin and want something funny", ("Goblin", "funny")),
        ("what to watch after Signal", ("Signal", "")),
        ("I loved romance", (None, "")),
        ("my favorite drama is Signal", ("Signal", "")),
        ("life after signal", (None, "")),  # nobody asks what to watch
        ("time travel", (None, "")),
    ],
)
def test_seen_title(query, seen):
    assert seen_title(query, lambda words: TITLES.get(words.lower())) == seen


@pytest.mark.parametrize(
    "query, tags",
    [
        ("female lead is a lawyer", [{"lawyer female lead", "attorney female lead"}]),
        ("male lead who is a chef", [{"chef male lead"}]),
        ("detective female lead", [{"detective female lead"}]),
        ("dramas about a female detective", [{"detective female lead"}]),
        ("strong female lead", []),
        ("lawyer drama", []),
        ("she is a prosecutor", [{"prosecutor female lead"}]),
        ("lead actress plays a teacher", [{"teacher female lead"}]),
        ("the doctor", []),
    ],
)
def test_lead_job(query, tags):
    assert lead_job(query) == tags
