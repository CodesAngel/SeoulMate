"""Limits and one-word actor names read from a search (issue #4, items 3, 4 and 11). No models or database."""

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from query_analyzer import QueryAnalyzer
from query_limits import FIRST_YEAR, LAST_YEAR, MAX_EPISODES, parse_query_limits

TITLE_YEARS = frozenset({"reply 1988", "school 2015", "tailed 1938"})


@pytest.mark.parametrize(
    "query, years",
    [
        ("best thriller of 2023", ((2023, 2023),)),
        ("2024 romance", ((2024, 2024),)),
        ("thriller 2022 or 2023", ((2022, 2022), (2023, 2023))),
        ("romcom from the 2000s", ((2000, 2009),)),
        ("melodrama 90s", ((1990, 1999),)),
        ("melodrama from the '90s", ((1990, 1999),)),
        ("late 2010s romance", ((2017, 2019),)),
        ("romance between 2015 and 2018", ((2015, 2018),)),
        ("romance 2015-2018", ((2015, 2018),)),
        ("thriller before 2010", ((FIRST_YEAR, 2009),)),
        ("romance after 2020", ((2021, LAST_YEAR),)),
        ("romance since 2020", ((2020, LAST_YEAR),)),
        # When the story happens, or a number in a title, is not when it aired
        ("set in the 1990s", ()),
        ("romance set in 1988", ()),
        ("reply 1988 cast", ()),
        ("school 2015", ()),
        ("twenty five twenty one", ()),
        ("room no. 9", ()),
    ],
)
def test_years(query, years):
    assert parse_query_limits(query, TITLE_YEARS).years == years


@pytest.mark.parametrize(
    "query, episodes",
    [
        ("short drama under 10 episodes", (1, 9)),
        ("less than 12 eps", (1, 11)),
        ("romance with 12 episodes or less", (1, 12)),
        ("up to 8 episodes", (1, 8)),
        ("more than 50 episodes", (51, MAX_EPISODES)),
        ("50+ episodes", (50, MAX_EPISODES)),
        ("16 episode romance", (16, 16)),
        ("16-episode romance", (16, 16)),
        ("8-12 episodes thriller", (8, 12)),
        ("dramas i can binge in a weekend", (1, 10)),
        ("short drama", None),
        ("2 or more male leads", None),
        ("season 2 episode 5", None),
        ("49 days", None),
    ],
)
def test_episodes(query, episodes):
    assert parse_query_limits(query, TITLE_YEARS).episodes == episodes


def test_both_limits_and_their_labels():
    limits = parse_query_limits("2023 thriller under 10 episodes")
    assert (limits.years, limits.episodes) == (((2023, 2023),), (1, 9))
    assert (limits.years_label, limits.episodes_label) == ("2023", "under 10 episodes")
    assert not limits.only_limits
    assert parse_query_limits("melodrama 90s").years_label == "the 1990s"


def test_only_limits_when_nothing_else_is_named():
    assert parse_query_limits("completed dramas from 2025").only_limits
    assert parse_query_limits("dramas I can binge in a weekend").only_limits
    assert not parse_query_limits("popular korean drama").only_limits


def test_distance():
    limits = parse_query_limits("romcom from the 2000s under 10 episodes")
    assert limits.year_distance([2009, 2010]) == 0
    assert limits.year_distance([2012]) == 3
    assert limits.year_distance([]) > 1000
    assert limits.episode_distance(9) == 0
    assert limits.episode_distance(16) == 7
    assert limits.episode_distance(0) > 1000  # unknown count


@pytest.mark.parametrize(
    "query, rating",
    [
        ("dramas rated above 9", (9.0, False)),
        ("highly rated dramas above 8.5", (8.5, False)),
        ("romance with a rating of at least 8", (8.0, True)),
        ("thriller rated 8.5 or higher", (8.5, True)),
        ("9+ rating", (9.0, True)),
        ("top rated thriller", None),
        ("rated dramas over 20 episodes", None),
        ("best rated thriller after 2020", None),
        ("room no. 9", None),
    ],
)
def test_ratings(query, rating):
    assert parse_query_limits(query).rating == rating


@pytest.mark.parametrize(
    "query, networks",
    [
        ("tvN dramas", ("tvN",)),
        ("jtbc or sbs romance", ("JTBC", "SBS")),
        ("KBS2 family drama", ("KBS2",)),
        ("disney+ thriller", ("Disney+",)),
        ("thriller not on netflix", ()),
        ("athena goddess of war", ()),
    ],
)
def test_networks(query, networks):
    assert parse_query_limits(query).networks == networks


@pytest.mark.parametrize(
    "query, episodes",
    [
        ("something really short", (1, 8)),
        ("super short thriller", (1, 8)),
        ("something short and funny", (1, 12)),
        ("quick watch", (1, 12)),
        ("girl with short hair", None),
        ("short film", None),
    ],
)
def test_short(query, episodes):
    assert parse_query_limits(query).episodes == episodes


@pytest.mark.parametrize(
    "query, origins",
    [
        ("webtoon based drama", ("webtoon",)),
        ("romance based on a webtoon", ("webtoon",)),
        ("webtoon thriller", ("webtoon",)),
        ("webtoon", ("webtoon",)),
        ("based on a novel", ("novel", "web novel")),
        ("web novel adaptation", ("web novel",)),
        ("thriller based on a true story", ("true story",)),
        # The story is about them
        ("drama about a webtoon artist", ()),
        ("trapped inside a novel or webtoon world", ()),
        ("romance with a writer", ()),
    ],
)
def test_origins(query, origins):
    assert parse_query_limits(query).origins == origins


@pytest.mark.parametrize(
    "query, completed",
    [
        ("completed dramas from 2026", True),
        ("completed webtoon romance", True),
        ("dramas that have ended", True),
        ("romance that finished airing", True),
        ("not ongoing thriller", True),
        # The visitor finished it, not the network
        ("i just finished goblin", False),
        ("i completed drama goblin", False),
        ("just completed the drama signal", False),
    ],
)
def test_completed(query, completed):
    assert parse_query_limits(query).completed is completed


def test_underrated_and_upcoming():
    assert parse_query_limits("underrated hidden gem").underrated
    assert parse_query_limits("upcoming dramas").upcoming
    assert not parse_query_limits("hidden identity")


@pytest.mark.parametrize(
    "query, only",
    [("tvN dramas", True), ("underrated hidden gem", True), ("dramas rated above 9", True), ("tvN romance", False)],
)
def test_nothing_but_limits(query, only):
    assert parse_query_limits(query).only_limits is only


STAGE_CREDITS = {"Rain": 11, "Key": 2, "Signal": 9, "Lee Min Ho": 16}


@pytest.mark.parametrize(
    "query, actors",
    [
        ("Rain", ["Rain"]),
        ("rain dramas", ["Rain"]),
        ("actor Key", ["Key"]),
        ("key", []),  # too few credits for an everyday word
        ("love in the rain", []),
        ("signal", []),  # a drama's title
        ("D.O.", ["Doh Kyung Soo"]),
    ],
)
def test_one_word_stage_names(query, actors):
    analyzer = QueryAnalyzer()
    analyzer.set_stage_names(STAGE_CREDITS, ["Signal"])
    assert analyzer.analyze(query)["entities"]["actors"] == actors


def test_relative_years():
    this_year = date.today().year
    assert parse_query_limits("last year's best dramas").years == ((this_year - 1, this_year - 1),)
    assert parse_query_limits("this year's romance").years == ((this_year, this_year),)
    assert parse_query_limits("thrillers of the last 3 years").years == ((this_year - 3, LAST_YEAR),)
