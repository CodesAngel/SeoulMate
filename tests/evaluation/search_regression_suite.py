"""
Live search regression suite for SeoulMate.

This suite checks intent routing and result behavior for the current product
semantics. Unlike the older broad accuracy evaluator, exact title queries are
expected to return similar recommendations, not the title itself.

Run after starting the backend:
    python tests/evaluation/search_regression_suite.py
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable

import requests

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

BASE_URL = os.environ.get("SEOULMATE_API_URL", "http://127.0.0.1:8001")
# Skips the API's limit of 60 searches a minute. Without the variable, requests leaves the header out.
HEADERS = {"X-SeoulMate-Key": os.environ.get("SEOULMATE_TRUSTED_KEY")}


@dataclass
class SearchCase:
    name: str
    params: dict
    checks: list[Callable[[dict], tuple[bool, str]]]


def titles(data: dict) -> list[str]:
    return [item.get("Title", "") for item in data.get("recommendations", [])]


def genres(data: dict) -> list[str]:
    return [item.get("Genre", "") for item in data.get("recommendations", [])]


def debug(data: dict) -> dict:
    return data.get("debug", {})


def has_debug_value(key: str, expected):
    def check(data: dict):
        actual = debug(data).get(key)
        return actual == expected, f"debug.{key} expected {expected!r}, got {actual!r}"

    return check


def no_exact_match(expected_genres):
    """Genres the API says it dropped to find anything; None for an exact search."""

    def check(data: dict):
        actual = (data.get("no_exact_match") or {}).get("genres")
        return actual == expected_genres, f"no_exact_match expected {expected_genres}, got {actual}"

    return check


def closest_for(**expected):
    """The parts of the query (years, episodes) the API says it left out."""

    def check(data: dict):
        missed = data.get("no_exact_match") or {}
        actual = {key: missed.get(key) for key in expected}
        return actual == expected, f"no_exact_match expected {expected}, got {actual}"

    return check


def all_aired_in(first: int, last: int):
    def check(data: dict):
        off = []
        for item in data.get("recommendations", []):
            years = [int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", str(item.get("Release Years", "")))]
            if not years or max(years) < first or min(years) > last:
                off.append((item.get("Title"), item.get("Release Years")))
        found = bool(titles(data))
        return found and not off, f"all results aired {first}-{last}, found={found}, off={off}"

    return check


def all_episodes_between(low: int, high: int):
    """Unknown counts fail: they can't be shown as an exact match."""

    def check(data: dict):
        counts = [int(float(item.get("episodes") or 0)) for item in data.get("recommendations", [])]
        return bool(counts) and all(low <= n <= high for n in counts), f"{low}-{high} episodes, got {counts}"

    return check


def all_in_genre(genre: str):
    def check(data: dict):
        return bool(genres(data)) and all(genre in g for g in genres(data)), f"all {genre}, got {genres(data)}"

    return check


def all_rated_above(low: float):
    def check(data: dict):
        ratings = [float(item.get("rating_value") or 0) for item in data.get("recommendations", [])]
        return bool(ratings) and min(ratings) > low, f"all rated above {low}, got {ratings}"

    return check


def all_on_network(network: str):
    def check(data: dict):
        found = [str(item.get("Network", "")) for item in data.get("recommendations", [])]
        return bool(found) and all(network in name for name in found), f"all on {network}, got {found}"

    return check


def none_still_airing(data: dict):
    today = date.today()
    off = []
    for item in data.get("recommendations", []):
        last = str(item.get("Release Years", "")).split(" - ")[-1].strip()
        try:
            ended = datetime.strptime(last, "%b %d, %Y").date() < today
        except ValueError:
            ended = False
        if not ended:
            off.append((item.get("Title"), last))
    return bool(titles(data)) and not off, f"all have ended, off={off}"


def writers_are(*names):
    def check(data: dict):
        off = [
            item.get("Title") for item in data.get("recommendations", [])
            if not set(names) & {w.strip() for w in str(item.get("screenwriters", "")).split(",")}
        ]
        return bool(titles(data)) and not off, f"all written by {names}, off={off}"

    return check


def reason_is(title: str, reason: str):
    def check(data: dict):
        found = {item.get("Title"): item.get("reason") for item in data.get("recommendations", [])}
        return found.get(title) == reason, f"reason for {title} is {reason!r}, got {found.get(title)!r}"

    return check


def none_aired(data: dict):
    today = date.today()
    off = []
    for item in data.get("recommendations", []):
        start = re.match(r"[A-Z][a-z]{2} \d{1,2}, \d{4}", str(item.get("Release Years", "")))
        if start and datetime.strptime(start.group(0), "%b %d, %Y").date() <= today:
            off.append(item.get("Title"))
    return bool(titles(data)) and not off, f"nothing already aired, off={off}"


def all_tagged(tags: set[str]):
    def check(data: dict):
        off = [
            item.get("Title")
            for item in data.get("recommendations", [])
            if not tags & {tag.strip() for tag in str(item.get("keywords", "")).split(",")}
        ]
        return bool(titles(data)) and not off, f"all tagged {sorted(tags)}, off={off}"

    return check


def no_tag(tag: str):
    def check(data: dict):
        off = [item.get("Title") for item in data.get("recommendations", []) if tag in str(item.get("keywords", "")).split(",")]
        return bool(titles(data)) and not off, f"nothing tagged {tag}, off={off}"

    return check


def no_results(data: dict):
    return not titles(data), f"no results expected, got {titles(data)}"


def title_absent(title: str):
    def check(data: dict):
        result_titles = titles(data)
        return title not in result_titles, f"{title!r} should not appear in results"

    return check


def title_in_top(expected: str, k: int = 3):
    def check(data: dict):
        top_titles = titles(data)[:k]
        return (
            expected in top_titles,
            f"{expected!r} expected in top {k}, got {top_titles}",
        )

    return check


def any_title_in_top(expected: list[str], k: int = 8):
    def check(data: dict):
        top_titles = titles(data)[:k]
        return (
            any(title in top_titles for title in expected),
            f"one of {expected!r} expected in top {k}, got {top_titles}",
        )

    return check


def no_title_word(word: str):
    def check(data: dict):
        result_titles = titles(data)
        bad = [title for title in result_titles if word.lower() in title.lower()]
        return not bad, f"literal word {word!r} leaked into titles: {bad}"

    return check


def no_genre(excluded: str):
    def check(data: dict):
        bad = [genre for genre in genres(data) if excluded.lower() in genre.lower()]
        return not bad, f"excluded genre {excluded!r} found in: {bad}"

    return check


def debug_list_contains(key: str, expected: str):
    def check(data: dict):
        values = debug(data).get(key, [])
        return expected in values, f"debug.{key} should contain {expected!r}: {values}"

    return check


def debug_list_contains_prefix(key: str, expected_prefix: str):
    def check(data: dict):
        values = debug(data).get(key, [])
        return any(str(value).startswith(expected_prefix) for value in values), (
            f"debug.{key} should contain prefix {expected_prefix!r}: {values}"
        )

    return check


def result_lists_differ(first: dict, second: dict) -> tuple[bool, str]:
    first_titles = titles(first)
    second_titles = titles(second)
    return first_titles != second_titles, (
        f"refresh should vary results, both were {first_titles}"
    )


CASES = [
    SearchCase(
        name="exact title uses similarity mode",
        params={"title": "Crash Landing on You", "top_n": 8, "debug": True},
        checks=[
            has_debug_value("search_mode", "title_similarity"),
            has_debug_value("bm25_weight", 0.0),
            has_debug_value("resolved_title", "Crash Landing on You"),
            title_absent("Crash Landing on You"),
            no_title_word("crash"),
            any_title_in_top(["King2Hearts", "Descendants of the Sun"], 3),
        ],
    ),
    SearchCase(
        name="alias resolves to title similarity",
        params={"title": "CLOY", "top_n": 8, "debug": True},
        checks=[
            has_debug_value("search_mode", "title_similarity"),
            has_debug_value("resolved_title", "Crash Landing on You"),
            title_absent("Crash Landing on You"),
        ],
    ),
    SearchCase(
        name="similar phrase resolves title",
        params={"title": "shows like Goblin", "top_n": 8, "debug": True},
        checks=[
            has_debug_value("search_mode", "similar_to"),
            has_debug_value("similar_to", "Guardian: The Lonely and Great God"),
            title_absent("Guardian: The Lonely and Great God"),
            any_title_in_top(["Kiss Goblin", "My Demon", "The Atypical Family"], 8),
        ],
    ),
    SearchCase(
        name="explicit similar_to excludes seed",
        params={
            "title": "similar to Business Proposal",
            "similar_to": "Business Proposal",
            "top_n": 8,
            "debug": True,
        },
        checks=[
            has_debug_value("search_mode", "similar_to"),
            has_debug_value("similar_to", "Business Proposal"),
            title_absent("Business Proposal"),
            any_title_in_top(["What's Wrong with Secretary Kim", "King the Land"], 3),
        ],
    ),
    SearchCase(
        name="romance excludes historical",
        params={"title": "romance drama without historical", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("excluded_genres", "Historical"),
            no_genre("Historical"),
        ],
    ),
    SearchCase(
        name="thriller excludes horror",
        params={"title": "thriller no horror", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("excluded_genres", "Horror"),
            no_genre("Horror"),
        ],
    ),
    SearchCase(
        name="actor query routes to actor mode",
        params={"title": "Park Seo Joon drama", "top_n": 8, "debug": True},
        checks=[
            has_debug_value("search_mode", "actor_based"),
            title_in_top("Itaewon Class", 3),
        ],
    ),
    SearchCase(
        name="theme query is not mistaken for actor mode",
        params={
            "title": "school bullying revenge drama",
            "top_n": 8,
            "debug": True,
        },
        checks=[
            lambda data: (
                debug(data).get("search_mode") != "actor_based",
                f"search mode should not be actor_based: {debug(data)}",
            ),
            title_in_top("The Glory", 3),
        ],
    ),
    SearchCase(
        name="seen titles are demoted",
        params={
            "title": "comedy drama",
            "top_n": 8,
            "seen_titles": "Business Proposal|What's Wrong with Secretary Kim",
            "debug": True,
        },
        checks=[
            lambda data: (
                "Business Proposal" not in titles(data)[:2],
                f"seen title was not demoted: {titles(data)[:5]}",
            ),
            lambda data: (
                "What's Wrong with Secretary Kim" not in titles(data)[:2],
                f"seen title was not demoted: {titles(data)[:5]}",
            ),
        ],
    ),
    SearchCase(
        name="mood prior supports funny drama",
        params={"title": "funny drama", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("extra_prior_terms", "mood:funny"),
            any_title_in_top(["Business Proposal", "Mr. Queen", "Gaus Electronics"], 5),
        ],
    ),
    SearchCase(
        name="relationship prior supports office romance",
        params={"title": "office romance", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("extra_prior_terms", "relationship:office romance"),
            any_title_in_top(["Business Proposal", "What's Wrong with Secretary Kim"], 3),
        ],
    ),
    SearchCase(
        name="setting prior supports school setting",
        params={"title": "school setting", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("extra_prior_terms", "setting:School"),
            any_title_in_top(["True Beauty", "Extraordinary You", "Weak Hero Class 1"], 5),
        ],
    ),
    SearchCase(
        name="occupation prior supports doctor drama",
        params={"title": "doctor drama", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("extra_prior_terms", "occupation:Doctor"),
            any_title_in_top(["Hospital Playlist", "Dr. Romantic", "Doctor Cha"], 5),
        ],
    ),
    SearchCase(
        name="specific occupation prior can beat broad romance",
        params={"title": "soldier romance", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("extra_prior_terms", "occupation:Soldier"),
            any_title_in_top(
                ["Descendants of the Sun", "Crash Landing on You", "The King 2 Hearts"],
                5,
            ),
        ],
    ),
    SearchCase(
        name="ending prior supports happy ending romance",
        params={"title": "romance with happy ending", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("extra_prior_terms", "ending:happy ending"),
            any_title_in_top(["Business Proposal", "King the Land", "Touch Your Heart"], 5),
        ],
    ),
    SearchCase(
        name="episode-count prior supports short drama",
        params={"title": "short drama", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("extra_prior_terms", "episode_count:short drama"),
            any_title_in_top(["The Glory", "Bloodhounds", "Move to Heaven"], 5),
        ],
    ),
    SearchCase(
        name="character prior supports strong female lead",
        params={"title": "strong female lead", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains_prefix("extra_prior_terms", "character:strong female lead"),
            any_title_in_top(["Strong Girl Bong Soon", "My Name", "The Glory"], 5),
        ],
    ),
    SearchCase(
        name="generic quality query avoids literal good/best matching",
        params={"title": "recommend me something good", "top_n": 8, "debug": True},
        checks=[
            has_debug_value("generic_quality_query", True),
            any_title_in_top(
                ["Crash Landing on You", "Reply 1988", "Hospital Playlist", "Signal"],
                5,
            ),
        ],
    ),
    SearchCase(
        name="typo title resolves to title similarity",
        params={"title": "crash landng on yu", "top_n": 8, "debug": True},
        checks=[
            has_debug_value("search_mode", "title_similarity"),
            has_debug_value("resolved_title", "Crash Landing on You"),
            title_absent("Crash Landing on You"),
            any_title_in_top(["King2Hearts", "Descendants of the Sun"], 3),
        ],
    ),
    SearchCase(
        name="multi-intent time travel thriller favors both concepts",
        params={"title": "time travel thriller", "top_n": 8, "debug": True},
        checks=[
            any_title_in_top(["Signal", "Tunnel", "Life on Mars", "Kairos"], 4),
        ],
    ),
    SearchCase(
        name="negated mood does not apply excluded mood prior",
        params={"title": "something emotional but not too dark", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("excluded_emotions", "dark"),
            lambda data: (
                "mood:dark" not in debug(data).get("extra_prior_terms", []),
                f"excluded dark prior should not apply: {debug(data).get('extra_prior_terms', [])}",
            ),
        ],
    ),
    SearchCase(
        name="recent drama uses recent quality priors",
        params={"title": "recent drama", "top_n": 8, "debug": True},
        checks=[
            has_debug_value("search_mode", "year_based"),
            any_title_in_top(["Queen of Tears", "Lovely Runner", "Doctor Slump"], 5),
        ],
    ),
    SearchCase(
        name="popular alias WWWSK resolves correctly",
        params={"title": "WWWSK", "top_n": 8, "debug": True},
        checks=[
            has_debug_value("search_mode", "title_similarity"),
            has_debug_value("resolved_title", "What's Wrong with Secretary Kim"),
            any_title_in_top(["Business Proposal", "Her Private Life", "King the Land"], 3),
        ],
    ),
    SearchCase(
        name="short typo Goblin resolves through alias",
        params={"title": "gobln", "top_n": 8, "debug": True},
        checks=[
            has_debug_value("resolved_title", "Guardian: The Lonely and Great God"),
            any_title_in_top(["Hotel del Luna", "My Love from the Star", "My Demon"], 5),
        ],
    ),
    SearchCase(
        name="negated sad ending prefers happy romance",
        params={"title": "romance no sad ending", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("excluded_emotions", "sad"),
            lambda data: (
                "ending:sad ending" not in debug(data).get("extra_prior_terms", []),
                f"sad ending prior should not apply: {debug(data).get('extra_prior_terms', [])}",
            ),
            any_title_in_top(["Business Proposal", "King the Land", "Touch Your Heart"], 5),
        ],
    ),
    SearchCase(
        name="zombie exclusion keeps thriller but removes zombie titles",
        params={"title": "thriller without zombies", "top_n": 8, "debug": True},
        checks=[
            debug_list_contains("excluded_genres", "Horror"),
            lambda data: (
                all("zombie" not in title.lower() for title in titles(data)[:8]),
                f"zombie title leaked into results: {titles(data)[:8]}",
            ),
            any_title_in_top(["Squid Game", "Signal", "Stranger", "Beyond Evil"], 5),
        ],
    ),
    # Issue #7: misspelled titles resolve to the drama; topic words don't.
    *[
        SearchCase(
            name=f"typo {query!r} resolves to {expected}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("resolved_title", expected)],
        )
        for query, expected in [
            ("squid gmae", "Squid Game"),
            ("goblinn", "Guardian: The Lonely and Great God"),
            ("skycastle", "SKY Castle"),
            ("signel", "Signal"),
            ("lovely runer", "Lovely Runner"),
        ]
    ],
    *[
        SearchCase(
            name=f"topic word {query!r} is not read as a misspelled title",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("resolved_title", None)],
        )
        for query in ["ghosts", "school", "detective", "office romance", "healing romance"]
    ],
    SearchCase(
        name="misspelled alias 'chiling romance' still resolves",
        params={"title": "chiling romance", "top_n": 8, "debug": True},
        checks=[has_debug_value("resolved_title", "Spooky in Love")],
    ),
    # Issue #6: soul swap / body swap phrasings.
    *[
        SearchCase(
            name=f"soul swap phrasing {query!r} puts Moon River first",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[title_in_top("Moon River", 1), title_in_top("Alchemy of Souls", 5)],
        )
        for query in ["soul exchange", "soul switch"]
    ],
    SearchCase(
        name="'body swap kdrama' keeps Alchemy of Souls (no Drama genre filter)",
        params={"title": "body swap kdrama", "top_n": 8, "debug": True},
        checks=[title_in_top("Alchemy of Souls", 5), title_in_top("Mr. Queen", 5)],
    ),
    # Issue #4 item 2: both spellings of one actor give the same dramas.
    *[
        SearchCase(
            name=f"actor spelling {query!r} finds the merged credits",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("search_mode", "actor_based")]
            + [title_in_top(title, 5) for title in expected],
        )
        for query, expected in [
            ("lee joon hyuk", ["City Hunter", "Love Scout"]),
            ("lee jun hyuk", ["City Hunter", "Love Scout"]),
            ("kim moo yul", ["Teach You a Lesson", "Juvenile Justice"]),
            ("kim mu yeol", ["Teach You a Lesson", "Juvenile Justice"]),
        ]
    ],
    # Tropes added 2026-12-08.
    *[
        SearchCase(
            name=f"trope {query!r} ranks {expected}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[any_title_in_top(expected, 3)],
        )
        for query, expected in [
            ("grim reaper", ["Tomorrow", "Guardian: The Lonely and Great God", "Hotel del Luna"]),
            ("revenge drama", ["The Glory", "Vincenzo", "Taxi Driver"]),
            ("first love", ["Reply 1997", "First Love Again"]),
            ("boss and secretary", ["What's Wrong with Secretary Kim", "Business Proposal"]),
            ("superpower", ["Moving", "Strong Girl Bong Soon"]),
            ("mind reading", ["I Hear Your Voice", "Pinocchio", "Hello Monster"]),
            ("dual personality", ["Kill Me, Heal Me", "Hyde, Jekyll, Me"]),
            ("ghost romance", ["Hotel del Luna", "Oh My Ghost", "The Master's Sun"]),
        ]
    ],
    # Genre words that match nothing fall back to the closest dramas, labelled (issue #4, item 1)
    SearchCase(
        name="actor + genre with no exact match shows the actor's dramas",
        params={"title": "Song Joong Ki thriller", "top_n": 8, "debug": True},
        checks=[no_exact_match(["Thriller"]), title_in_top("Vincenzo", 3)],
    ),
    SearchCase(
        name="actor + genre with exact matches is not loosened",
        params={"title": "Song Joong Ki romance", "top_n": 8, "debug": True},
        checks=[no_exact_match(None), title_in_top("Descendants of the Sun", 3), title_absent("Vincenzo")],
    ),
    SearchCase(
        name="a year filter stays strict when genre words are dropped",
        params={"title": "Song Joong Ki thriller", "year": 2021, "top_n": 8, "debug": True},
        checks=[
            no_exact_match(["Thriller"]),
            lambda data: (titles(data) == ["Vincenzo"], f"only Vincenzo aired in 2021, got {titles(data)}"),
        ],
    ),
    SearchCase(
        name="a genre filter the visitor chose is never dropped",
        params={"title": "Song Joong Ki", "genre": "Thriller", "top_n": 8, "debug": True},
        checks=[no_exact_match(None), no_results],
    ),
    # Words that are a topic, a person or a limit, not part of a title (issue #4, item 4)
    *[
        SearchCase(
            name=f"not read as title words: {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("resolved_title", None), no_exact_match(None), *checks],
        )
        for query, checks in [
            ("gumiho", [title_in_top("Tale of the Nine-Tailed", 3), title_in_top("My Girlfriend Is a Gumiho", 3)]),
            ("Rain", [title_in_top("Full House", 3), title_absent("Something in the Rain"), title_absent("Love Rain")]),
            ("Rain dramas", [title_in_top("Ghost Doctor", 3), title_absent("Something in the Rain")]),
            ("D.O.", [title_in_top("100 Days My Prince", 1), title_absent("D.P."), title_absent("D-Day")]),
            ("dramas rated above 9", [all_rated_above(9), title_absent("Room No. 9")]),
            ("underrated hidden gem", [all_rated_above(7.9), title_absent("Hidden Identity"), title_absent("Secret Garden")]),
            ("tvN dramas", [all_on_network("tvN"), title_in_top("Crash Landing on You", 5)]),
            ("tvN romance", [all_on_network("tvN"), all_in_genre("Romance")]),
            ("BL drama", [title_in_top("Semantic Error", 1), title_absent("The King of Dramas")]),
            ("upcoming dramas", [none_aired, title_absent("Dramaworld")]),
            ("dramas where the male lead dies", [title_in_top("Mr. Sunshine", 3), title_absent("The King of Dramas")]),
        ]
    ],
    *[
        SearchCase(
            name=f"title with a topic or name word {query!r} stays a title",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("resolved_title", expected)],
        )
        for query, expected in [
            ("my girlfriend is a gumiho", "My Girlfriend Is a Gumiho"),
            ("my roomate is a gumiho", "My Roommate Is a Gumiho"),
            ("something in the rain", "Something in the Rain"),
        ]
    ],
    SearchCase(
        name="a rating nothing reaches shows the best rated, labelled",
        params={"title": "dramas rated above 9.5", "top_n": 8, "debug": True},
        checks=[closest_for(other=["rated above 9.5"]), title_in_top("When Life Gives You Tangerines", 1)],
    ),
    # Actors with colliding names (issue #4, item 9)
    SearchCase(
        name="'Song Kang' is not Song Kang Ho",
        params={"title": "Song Kang", "top_n": 10, "debug": True},
        checks=[title_in_top("Sweet Home", 3), title_absent("Uncle Samsik")],
    ),
    SearchCase(
        name="'Kim Soo Hyun' leaves out his namesake's dramas",
        params={"title": "Kim Soo Hyun", "top_n": 10, "debug": True},
        checks=[title_in_top("My Love from the Star", 3), title_absent("A-Teen")],
    ),
    # A series named as one (item 10)
    *[
        SearchCase(
            name=f"series {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[title_in_top(title, len(expected)) for title in expected],
        )
        for query, expected in [
            ("Reply series", ["Reply 1997", "Reply 1994", "Reply 1988"]),
            ("reply", ["Reply 1997", "Reply 1994", "Reply 1988"]),
            ("Hospital Playlist series", ["Hospital Playlist", "Hospital Playlist Season 2"]),
        ]
    ],
    # Both halves of the search count (item 12)
    *[
        SearchCase(
            name=f"both halves of {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=checks,
        )
        for query, checks in [
            ("sageuk romance", [all_in_genre("Historical"), title_in_top("The Red Sleeve", 3)]),
            ("time travel romance", [all_in_genre("Romance"), title_absent("Signal")]),
            ("fantasy romance", [title_absent("Business Proposal"), title_in_top("Hotel del Luna", 3)]),
            ("zombie", [title_absent("Squid Game"), title_absent("Signal"), title_in_top("All of Us Are Dead", 3)]),
        ]
    ],
    # Which lead has the job (item 13)
    *[
        SearchCase(
            name=f"job of the lead {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[all_tagged(tags), title_absent("Queen of Tears")],
        )
        for query, tags in [
            ("female lead is a lawyer", {"Lawyer Female Lead", "Attorney Female Lead"}),
            ("male lead is a chef", {"Chef Male Lead"}),
            ("dramas with a female detective", {"Detective Female Lead"}),
        ]
    ],
    # Endings (item 14)
    *[
        SearchCase(
            name=f"ending {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("resolved_title", None), *checks],
        )
        for query, checks in [
            ("dramas with a sad ending", [title_absent("Queen of Tears"), title_absent("Happy Ending Romance"), title_in_top("Youth of May", 3)]),
            ("romance with sad ending", [title_absent("Queen of Tears"), title_absent("Business Proposal")]),
            ("happy ending", [title_in_top("Business Proposal", 3)]),
        ]
    ],
    # The drama just seen is the one to go by (item 15)
    *[
        SearchCase(
            name=f"just seen {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("similar_to", seed), title_absent(seed)],
        )
        for query, seed in [
            ("I just finished Goblin and I'm sad", "Guardian: The Lonely and Great God"),
            ("if I liked Business Proposal", "Business Proposal"),
            ("I loved Vincenzo", "Vincenzo"),
        ]
    ],
    # Entries not aired, without a genre or not a drama of their own come last (item 16)
    SearchCase(
        name="a season that hasn't aired is not what to watch next",
        params={"title": "Extraordinary Attorney Woo", "top_n": 8, "debug": True},
        checks=[title_absent("Extraordinary Attorney Woo Season 2")],
    ),
    SearchCase(
        name="an unaired drama is still found by name",
        params={"title": "Solo Leveling", "top_n": 8, "debug": True},
        checks=[has_debug_value("resolved_title", "Solo Leveling")],
    ),
    # Korean-script searches (issue #4, item 6)
    *[
        SearchCase(
            name=f"Korean title {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("resolved_title", expected), title_absent(expected)],
        )
        for query, expected in [
            ("사랑의 불시착", "Crash Landing on You"),
            ("도깨비", "Guardian: The Lonely and Great God"),
            ("오징어 게임", "Squid Game"),
            ("응답하라 1988", "Reply 1988"),
            ("더 글로리", "The Glory"),
        ]
    ],
    *[
        SearchCase(
            name=f"Korean search {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=checks,
        )
        for query, checks in [
            ("박보영", [has_debug_value("search_mode", "actor_based"), title_in_top("Strong Girl Bong Soon", 3)]),
            ("김수현", [has_debug_value("search_mode", "actor_based"), title_in_top("My Love from the Star", 3)]),
            ("신원호 감독", [has_debug_value("director", "Shin Won Ho"), title_in_top("Reply 1988", 3)]),
            ("사랑의 불시착 같은 드라마", [has_debug_value("similar_to", "Crash Landing on You"), title_in_top("Descendants of the Sun", 3)]),
            ("좀비 드라마", [title_in_top("All of Us Are Dead", 3)]),
            ("tvN 로맨스", [all_on_network("tvN"), all_in_genre("Romance")]),
        ]
    ],
    # "not", "without" and "no" leave things out (issue #4, item 5)
    *[
        SearchCase(
            name=f"leaves out {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("resolved_title", None), *checks],
        )
        for query, checks in [
            ("romance without love triangle", [all_in_genre("Romance"), no_tag("Love Triangle")]),
            ("not sad romance", [all_in_genre("Romance"), no_genre("Melodrama")]),
            ("romance without amnesia", [all_in_genre("Romance"), no_tag("Amnesia")]),
            ("romance without time travel", [all_in_genre("Romance"), no_tag("Time Travel")]),
            ("romcom without chaebol", [no_tag("Conglomerate"), no_tag("Rich Family")]),
            ("thriller without romance", [all_in_genre("Thriller"), no_genre("Romance")]),
            ("drama without a love triangle or amnesia", [no_tag("Love Triangle"), no_tag("Amnesia"), title_absent("The King of Dramas")]),
            ("thriller not on netflix", [all_in_genre("Thriller"), title_absent("Squid Game")]),
            ("romance no more than 16 episodes", [all_in_genre("Romance"), all_episodes_between(1, 16)]),
        ]
    ],
    *[
        SearchCase(
            name=f"title with a negation {query!r} stays a title",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("resolved_title", expected)],
        )
        for query, expected in [("no gain no love", "No Gain, No Love"), ("marriage not dating", "Marriage, Not Dating")]
    ],
    # "like X but Y" follows both halves (issue #4, item 7)
    *[
        SearchCase(
            name=f"like X but Y: {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("similar_to", seed), title_absent(seed), no_exact_match(None), *checks],
        )
        for query, seed, checks in [
            ("something like Crash Landing on You but historical", "Crash Landing on You", [all_in_genre("Historical")]),
            ("like Goblin but funny", "Guardian: The Lonely and Great God", [all_in_genre("Comedy")]),
            ("like Signal but not sad", "Signal", [no_genre("Melodrama"), title_in_top("Stranger", 3)]),
            ("like Crash Landing on You but without north korea", "Crash Landing on You", [title_absent("King2Hearts"), title_in_top("Descendants of the Sun", 3)]),
            ("like Squid Game but shorter", "Squid Game", [all_episodes_between(1, 8)]),
        ]
    ],
    SearchCase(
        name="a title containing 'but' is not cut",
        params={"title": "like Thirty but Seventeen", "top_n": 8, "debug": True},
        checks=[has_debug_value("similar_to", "Thirty but Seventeen"), has_debug_value("twist", "")],
    ),
    # Directors (issue #4, item 8)
    *[
        SearchCase(
            name=f"director search {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[has_debug_value("director", name), *[title_in_top(title, 4) for title in expected]],
        )
        for query, name, expected in [
            ("director Shin Won Ho", "Shin Won Ho", ["Reply 1988", "Hospital Playlist", "Prison Playbook"]),
            ("directed by Kim Won Seok", "Kim Won Suk", ["Signal", "My Mister"]),
            ("Lee Eung Bok", "Lee Eung Bok", ["Mr. Sunshine", "Descendants of the Sun"]),
        ]
    ],
    SearchCase(
        name="an actor who shares a director's name stays an actor without the cue",
        params={"title": "Shin Won Ho", "top_n": 8, "debug": True},
        checks=[has_debug_value("search_mode", "actor_based"), title_in_top("Big", 3)],
    ),
    # Same writer, origins and the follow-ups found on the way (issue #4, items 17 and 18)
    *[
        SearchCase(
            name=f"follow-up {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[no_exact_match(None), *checks],
        )
        for query, checks in [
            ("dramas like My Mister", [title_in_top("My Liberation Notes", 8)]),
            ("like Signal", [any_title_in_top(["Kingdom", "Ghost", "Sign", "Revenant"], 8)]),
            ("webtoon based drama", [title_in_top("Itaewon Class", 5), title_absent("Today's Webtoon")]),
            ("thriller based on a webtoon", [all_in_genre("Thriller"), title_in_top("All of Us Are Dead", 5)]),
            ("romance not based on a webtoon", [all_in_genre("Romance"), title_absent("True Beauty")]),
            ("drama about a webtoon artist", [title_in_top("Today's Webtoon", 8), title_absent("Itaewon Class")]),
            ("웹툰 원작 드라마", [title_in_top("Itaewon Class", 5)]),
            ("IU drama", [title_in_top("Hotel del Luna", 3), title_in_top("My Mister", 5)]),
            ("Park Seo Joon drama", [title_in_top("What's Wrong with Secretary Kim", 3), title_in_top("Itaewon Class", 3)]),
            ("something really short", [all_episodes_between(1, 8)]),
            ("something short and funny", [all_episodes_between(1, 12), all_in_genre("Comedy")]),
            ("female judge", [title_in_top("The Judge from Hell", 2), title_in_top("Miss Hammurabi", 4), title_in_top("Judge vs. Judge", 4)]),
            ("romance thriller", [all_in_genre("Romance"), all_in_genre("Thriller")]),
            ("action comedy", [all_in_genre("Action"), all_in_genre("Comedy")]),
            ("family mystery", [has_debug_value("resolved_title", None)]),
            ("Kim Ji Hoon", [title_absent("Go Ho's Starry Night"), title_absent("Dear X Who Doesn't Love Me")]),
            ("Kim Jae Won", [title_in_top("King the Land", 1), title_absent("Can You Hear My Heart")]),
            ("completed dramas from 2026", [all_aired_in(2026, 2026), none_still_airing]),
            ("completed romance dramas", [all_in_genre("Romance"), none_still_airing]),
            ("time travel romance 2022", [all_aired_in(2022, 2022), title_in_top("Again My Life", 4)]),
            ("revenge thriller 2023", [all_aired_in(2023, 2023), all_in_genre("Thriller")]),
        ]
    ],
    # The page's filters are strict, also for "like X"
    *[
        SearchCase(name=f"filters {params}", params={"top_n": 8, "debug": True, **params}, checks=checks)
        for params, checks in [
            ({"title": "dramas like My Mister", "max_episodes": 12}, [all_episodes_between(1, 12), title_in_top("Hospital Playlist", 4)]),
            ({"title": "My Mister", "max_episodes": 12}, [all_episodes_between(1, 12), title_in_top("Hospital Playlist", 4)]),
            ({"title": "romance", "network": "tvN", "min_episodes": 13, "max_episodes": 16}, [all_on_network("tvN"), all_episodes_between(13, 16), all_in_genre("Romance")]),
            ({"title": "thriller", "origin": "webtoon", "completed": True}, [all_in_genre("Thriller"), none_still_airing, title_in_top("All of Us Are Dead", 8)]),
            ({"title": "romance", "network": "no such network"}, [no_results]),
        ]
    ],
    SearchCase(
        name="like X says why a drama is there",
        params={"title": "dramas like My Mister", "top_n": 8, "debug": True},
        checks=[reason_is("My Liberation Notes", "Same writer: Park Hae Young")],
    ),
    # Searches by writer
    *[
        SearchCase(name=f"writer {query!r}", params={"title": query, "top_n": 4, "debug": True}, checks=checks)
        for query, checks in [
            ("dramas by Kim Eun Sook", [writers_are("Kim Eun Sook"), title_in_top("Guardian: The Lonely and Great God", 1)]),
            ("Kim Eun Sook romance", [writers_are("Kim Eun Sook"), all_in_genre("Romance")]),
            ("who wrote Signal", [writers_are("Kim Eun Hee"), title_absent("Ghost Doctor"), title_in_top("Kingdom", 4)]),
            ("same writer as My Mister", [writers_are("Park Hae Young"), title_in_top("My Liberation Notes", 4)]),
            ("Hong sisters", [writers_are("Hong Jeong Eun", "Hong Mi Ran"), title_in_top("Hotel del Luna", 4)]),
            ("Park Ji Eun dramas", [writers_are("Park Ji Eun"), title_in_top("Crash Landing on You", 1)]),
            ("김은숙 작가 드라마", [writers_are("Kim Eun Sook")]),
            ("dramas by Lee Min Ho", [has_debug_value("writers", []), title_in_top("The Heirs", 4)]),
            ("romance with a writer", [has_debug_value("writers", []), all_in_genre("Romance")]),
        ]
    ],
    SearchCase(
        name="the closest dramas for a missed genre go by how near their genres are",
        params={"title": "Song Joong Ki thriller", "top_n": 8, "debug": True},
        checks=[no_exact_match(["Thriller"]), title_in_top("Vincenzo", 1)],
    ),
    # Years, decades and episode counts in the search are limits (issue #4, items 3 and 11)
    *[
        SearchCase(
            name=f"limit {query!r}",
            params={"title": query, "top_n": 8, "debug": True},
            checks=[no_exact_match(None), *checks],
        )
        for query, checks in [
            ("best thriller of 2023", [all_aired_in(2023, 2023), all_in_genre("Thriller")]),
            ("2024 romance", [all_aired_in(2024, 2024), all_in_genre("Romance")]),
            ("completed dramas from 2025", [all_aired_in(2025, 2025)]),
            ("romcom from the 2000s", [all_aired_in(2000, 2009), title_in_top("Coffee Prince", 5)]),
            ("short drama under 10 episodes", [all_episodes_between(1, 9)]),
            ("dramas I can binge in a weekend", [all_episodes_between(1, 10)]),
            ("sageuk over 50 episodes", [all_episodes_between(51, 10_000), all_in_genre("Historical")]),
            ("thriller 2021 under 10 episodes", [all_aired_in(2021, 2021), all_episodes_between(1, 9)]),
            ("Song Joong Ki 2016", [all_aired_in(2016, 2016), title_in_top("Descendants of the Sun", 1)]),
        ]
    ],
    SearchCase(
        name="a decade without dramas shows the closest ones, labelled",
        params={"title": "melodrama 90s", "top_n": 8, "debug": True},
        checks=[closest_for(genres=[], years="the 1990s"), all_in_genre("Melodrama"), all_aired_in(2000, 2010)],
    ),
    SearchCase(
        name="a year filter wins over the year in the search",
        params={"title": "2024 romance", "year": 2016, "top_n": 8, "debug": True},
        checks=[no_exact_match(None), all_aired_in(2016, 2016)],
    ),
    SearchCase(
        name="the decade a story is set in is not when it aired",
        params={"title": "set in the 1990s", "top_n": 8, "debug": True},
        checks=[no_exact_match(None), title_in_top("Reply 1997", 5)],
    ),
    SearchCase(
        name="a year in a title is not a limit",
        params={"title": "Reply 1988", "top_n": 8, "debug": True},
        checks=[has_debug_value("resolved_title", "Reply 1988"), title_in_top("Reply 1997", 3)],
    ),
    SearchCase(
        name="bored vague query uses quality fallback",
        params={"title": "i am bored what should i watch", "top_n": 8, "debug": True},
        checks=[
            has_debug_value("generic_quality_query", True),
            any_title_in_top(["Crash Landing on You", "Reply 1988", "Hospital Playlist"], 5),
        ],
    ),
]


SIMILARITY_STABILITY_SEEDS = [
    "Teach You a Lesson",
    "Agent Kim Reactivated",
    "Yumi's Cells Season 3",
    "The Legend of Kitchen Soldier",
    "Phantom Lawyer",
]


def fetch(params: dict) -> dict:
    response = requests.get(f"{BASE_URL}/recommend", params=params, headers=HEADERS, timeout=25)
    response.raise_for_status()
    return response.json()


def run_case(case: SearchCase) -> bool:
    data = fetch(case.params)
    print(f"\nCASE: {case.name}")
    print(
        "debug:",
        {
            key: debug(data).get(key)
            for key in [
                "search_mode",
                "resolved_title",
                "resolved_source",
                "similar_to",
                "semantic_weight",
                "bm25_weight",
                "excluded_genres",
                "excluded_themes",
                "seen_titles_penalized",
                "extra_prior_terms",
            ]
        },
    )
    print("top:", titles(data)[:8])

    passed = True
    for check in case.checks:
        ok, message = check(data)
        if ok:
            print(f"  PASS: {message}")
        else:
            print(f"  FAIL: {message}")
            passed = False
    return passed


def run_refresh_check() -> bool:
    first = fetch({"title": "comedy drama", "top_n": 8, "refresh": 1, "debug": True})
    second = fetch({"title": "comedy drama", "top_n": 8, "refresh": 2, "debug": True})
    ok, message = result_lists_differ(first, second)
    print("\nCASE: refresh varies broad browse results")
    print("refresh=1:", titles(first)[:8])
    print("refresh=2:", titles(second)[:8])
    print(f"  {'PASS' if ok else 'FAIL'}: {message}")
    return ok


def run_similarity_stability_check(seed: str) -> bool:
    """The ranked head must not depend on how many results the caller requests."""
    responses = {
        top_n: fetch({"title": seed, "top_n": top_n, "debug": True})
        for top_n in (3, 10, 50)
    }
    top_threes = {top_n: titles(data)[:3] for top_n, data in responses.items()}
    expected = top_threes[3]
    stable = all(result == expected for result in top_threes.values())
    seed_absent = all(seed not in titles(data) for data in responses.values())
    similarity_mode = all(
        debug(data).get("search_mode") == "title_similarity"
        for data in responses.values()
    )
    passed = stable and seed_absent and similarity_mode

    print(f"\nCASE: title similarity is top_n-stable for {seed}")
    for top_n, result in top_threes.items():
        print(f"top_n={top_n}: {result}")
    print(
        f"  {'PASS' if passed else 'FAIL'}: "
        f"stable={stable}, seed_absent={seed_absent}, "
        f"title_similarity_mode={similarity_mode}"
    )
    return passed


def main() -> int:
    try:
        health = requests.get(f"{BASE_URL}/", timeout=8)
        health.raise_for_status()
    except Exception as exc:
        print(f"Backend is not reachable at {BASE_URL}: {exc}")
        return 2

    passed = 0
    total = len(CASES) + len(SIMILARITY_STABILITY_SEEDS) + 1
    for case in CASES:
        if run_case(case):
            passed += 1

    for seed in SIMILARITY_STABILITY_SEEDS:
        if run_similarity_stability_check(seed):
            passed += 1

    if run_refresh_check():
        passed += 1

    print("\n" + "=" * 60)
    print(f"SEARCH REGRESSION SUMMARY: {passed}/{total} passed ({passed / total:.1%})")
    print("=" * 60)
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
