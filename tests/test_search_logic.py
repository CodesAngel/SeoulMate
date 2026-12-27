"""
Query analysis, personalization and analytics-log rules that need no models or database.
Run: .venv/Scripts/python.exe tests/test_search_logic.py  (also works under pytest)
"""

import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
for path in (PROJECT_ROOT, BACKEND_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import analytics
from personalization import PersonalizationEngine
from query_analyzer import QueryAnalyzer, QueryIntent

ANALYZER = QueryAnalyzer()


def analyze(query):
    result = ANALYZER.analyze(query)
    return result["intent"], set(result["entities"]["genres"]), set(result["entities"]["exclude_genres"])


def test_genres_match_whole_words_only():
    assert "Law" not in analyze("flawless revenge")[1]
    assert "Life" not in analyze("afterlife fantasy")[1]
    assert "Drama" not in analyze("body swap kdrama")[1]
    # Plurals and common endings still count
    assert "Law" in analyze("lawyers and courts")[1]
    assert "Romance" in analyze("enemies to lovers")[1]
    assert "Music" in analyze("band and musicians coming of age")[1]


def test_exclusion_stops_at_clause_end():
    _, genres, excluded = analyze("not too dark, but funny")
    assert "Comedy" in genres
    assert "Comedy" not in excluded


def test_intent_patterns_need_word_boundaries():
    assert analyze("i'd like romance")[0] != QueryIntent.SIMILAR_TO
    assert analyze("firefighter drama")[0] != QueryIntent.TRENDING
    assert analyze("reporters and the news")[0] != QueryIntent.YEAR_BASED
    assert analyze("dramas like Crash Landing on You")[0] == QueryIntent.SIMILAR_TO
    assert analyze("something like goblin")[0] == QueryIntent.SIMILAR_TO
    assert analyze("set in the 1990s")[0] == QueryIntent.YEAR_BASED


def test_personalization_keeps_relevance():
    # Ten dramas in relevance order; the user mildly likes the genre of the last one.
    results = [{"Title": f"Drama {i}", "Genre": "Thriller"} for i in range(9)]
    results.append({"Title": "Drama 9", "Genre": "Romance"})
    profile = {"preferences": {"genres": {"Romance": 0.3, "Thriller": 0.0}}}
    ranked = PersonalizationEngine().personalize_results(results, profile)
    # A small preference must not lift the least relevant result over the most relevant one.
    assert ranked[0]["Title"] == "Drama 0"


def test_common_genre_taste_counts_less():
    # Rating medical dramas also records a taste for Drama, which most dramas have.
    # With rarity weights the rare Medical genre must lift a drama more than Drama does.
    engine = PersonalizationEngine()
    engine.genre_rarity = {"medical": 1.0, "drama": 0.2}
    results = [
        {"Title": "Plain", "Genre": "Drama"},
        {"Title": "Hospital", "Genre": "Medical"},
    ]
    profile = {"preferences": {"genres": {"Drama": 1.0, "Medical": 1.0}}}
    ranked = engine.personalize_results(results, profile)
    assert ranked[0]["Title"] == "Hospital"
    assert ranked[0]["boost_multiplier"] > ranked[1]["boost_multiplier"]


def test_diversity_is_high_for_even_tastes():
    engine = PersonalizationEngine()
    even = engine._calculate_preference_diversity({"A": 0.5, "B": 0.5, "C": 0.5})
    focused = engine._calculate_preference_diversity({"A": 1.0, "B": 0.0, "C": 0.0})
    assert even > focused


def test_analytics_log_rotates_at_cap():
    old_cap = analytics.MAX_LOG_BYTES
    try:
        analytics.MAX_LOG_BYTES = 200
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "log.jsonl"
            for i in range(20):
                analytics.append_jsonl(log, {"i": i, "pad": "x" * 20})
            assert log.stat().st_size <= 200
            assert (Path(folder) / "log.jsonl.1").exists()
            assert not (Path(folder) / "log.jsonl.2").exists()
    finally:
        analytics.MAX_LOG_BYTES = old_cap


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print(f"PASS {name}")
