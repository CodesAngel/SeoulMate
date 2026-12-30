from fastapi import Depends, FastAPI, Query, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from typing import Literal, Optional
import logging
import os
import pickle
import faiss
import numpy as np
from sentence_transformers import SentenceTransformer, CrossEncoder
from dotenv import load_dotenv
from rapidfuzz import process, fuzz
from rapidfuzz.distance import OSA
from functools import lru_cache
from rank_bm25 import BM25Plus
import threading
import uuid
import time
import json
import re
import random
import unicodedata
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime
from itertools import combinations
from pathlib import Path
import math
import sys

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from request_log import setup_logging

# backend/.env also holds the SEOULMATE_* settings; a variable that is already set wins.
load_dotenv(Path(__file__).with_name(".env"))
setup_logging()  # before the other imports, so their first lines are JSON too
logger = logging.getLogger("seoulmate.app")

# Import Phase 1 enhancements
from query_analyzer import ACTOR_ALIASES, STAGE_NAME_FILLER, QueryAnalyzer, QueryIntent, get_search_strategy
from korean import TITLES as KOREAN_TITLES, KoreanSearch
from query_limits import FILLER, MAX_EPISODES, QueryLimits, parse_query_limits
from query_parts import (
    ALL_OF,
    DIRECTOR_OF,
    WRITER_CUE,
    WRITER_NICKNAMES,
    WRITER_OF,
    MOOD_GROUPS,
    MOODS,
    SERIES,
    DIRECTOR_CUE,
    DirectorFinder,
    lead_job,
    plain_twist,
    seen_title,
    split_exclusions,
    twist_splits,
)
from catalog_facts import attach_screenwriters, described_with_job, drama_origins, has_ended, split_names
from analytics import clean_logs_daily, get_tracker

# Import Phase 2 enhancements
from user_profile import get_profile_manager
from personalization import get_personalization_engine
from database.models import Drama
from model_paths import folder_name, index_model_name, select_bi_encoder, select_cross_encoder
from rerank_text import reranker_document
from similar_people import SimilarActors
from suggest import Suggester
from database.session import SessionLocal, use_api_timeouts
from database.settings import get_database_settings, storage_url
from auth import AuthenticatedUser, optional_user, require_user
import user_library
from user_library import router as user_library_router
from community import community_router
from moderation import router as moderation_router
from wrapped import router as wrapped_router
from list_extras import router as list_extras_router
from server import set_up_server, warm_up

# ======================================================
# CONFIGURATION
# ======================================================
MODEL_NAME = "paraphrase-multilingual-mpnet-base-v2"
BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
# Override to point the backend at an alternate training tree, e.g.
# SEOULMATE_TRAINING_DIR="training-new/output" to test the training-new artifacts
# without touching the production default.
TRAINING_DIR = PROJECT_DIR / os.environ.get("SEOULMATE_TRAINING_DIR", "training")
RANKING_DIR = BASE_DIR / "ranking"

MODEL_DIR = str(TRAINING_DIR / "models")
INDEX_DIR = str(TRAINING_DIR / "faiss_index")
GENERATED_INDEX_DIR = str(RANKING_DIR / "indexes")
RANKING_CONFIG_DIR = str(RANKING_DIR / "config")

# ======================================================
# FASTAPI SETUP
# ======================================================
app = FastAPI(
    title="SeoulMate Kdrama Recommendation API",
    version="4.0 (Phase 1)",
    description="Intelligent K-Drama recommendations with AI-powered query understanding and user analytics",
    # Without this, /docs and /redoc are off too. The local start scripts switch it on.
    openapi_url="/openapi.json" if os.getenv("SEOULMATE_DOCS") == "1" else None,
)

use_api_timeouts()
database_settings = get_database_settings()
frontend_origins = {
    database_settings.frontend_url.rstrip("/"),
    "http://localhost:3000",
    "http://127.0.0.1:3000",
}

set_up_server(app, sorted(frontend_origins))
app.include_router(user_library_router)


def record_library_taste(user_id, catalog_index, interaction_type, rating=None):
    """Ratings and watchlist saves in the library update the search taste profile."""
    if not 0 <= catalog_index < len(metadata):
        return
    get_profile_manager().update_from_interaction(
        user_id=user_id,
        drama_data=metadata[catalog_index],
        interaction_type=interaction_type,
        rating=rating,
    )


user_library.taste_listener = record_library_taste
app.include_router(community_router)
app.include_router(moderation_router)
app.include_router(wrapped_router)
app.include_router(list_extras_router)

# ======================================================
# STAGE 1 — LOAD MODELS & INDEXES
# ======================================================
logger.info("Stage 1: Loading models and FAISS index...")

# The bi-encoder must be the model that built the FAISS index, and a newly trained
# model is only used once chosen on purpose: see backend/model_paths.py for the order
# (SEOULMATE_BI_ENCODER, the index's build_info.json, training/models/active_models.json,
# then the first model folder).
selected_bi_encoder, bi_encoder_reason = select_bi_encoder(MODEL_DIR, INDEX_DIR)
selected_cross_encoder, cross_encoder_reason = select_cross_encoder(MODEL_DIR)

# Using fine-tuned cross-encoder trained on K-drama data, if present.
CROSS_ENCODER_MODEL = (
    str(selected_cross_encoder)
    if selected_cross_encoder
    else str(TRAINING_DIR / "models" / "cross-enc-excellent")
)

if selected_bi_encoder:
    model_path = str(selected_bi_encoder)
    logger.info(f"Loading fine-tuned bi-encoder from: {model_path} ({bi_encoder_reason})")
    model = SentenceTransformer(model_path)
else:
    model_path = MODEL_NAME
    logger.info(f"No fine-tuned model found, using pretrained: {MODEL_NAME}")
    model = SentenceTransformer(MODEL_NAME, cache_folder=MODEL_DIR)

index_built_with = index_model_name(INDEX_DIR)
if index_built_with and index_built_with != folder_name(model_path):
    logger.warning(
        f"WARNING: the index was built with '{index_built_with}' but queries use "
        f"'{folder_name(model_path)}'; results will be poor until the index is rebuilt."
    )

# E5 models expect "query: "/"passage: " prefixes on input text for correct
# asymmetric retrieval; MPNet and other non-E5 models don't use this convention.
IS_E5_MODEL = "e5" in model_path.lower()
if IS_E5_MODEL:
    logger.info("Detected E5-family model — applying query:/passage: prefixes to encoded text.")

index = faiss.read_index(os.path.join(INDEX_DIR, "index.faiss"))

with open(os.path.join(INDEX_DIR, "meta.pkl"), "rb") as f:
    metadata = pickle.load(f)


POSTER_BUCKET = "drama-posters"


def attach_catalog_storage(dramas):
    """Attach canonical PostgreSQL IDs, metadata, and public Storage URLs."""

    with SessionLocal() as session:
        catalog_rows = list(
            session.execute(
                select(
                    Drama.id,
                    Drama.catalog_index,
                    Drama.title,
                    Drama.image_id,
                    Drama.watchers,
                    Drama.poster_original_key,
                    Drama.poster_thumbnail_key,
                ).order_by(Drama.catalog_index)
            ).all()
        )
    if len(catalog_rows) != len(dramas):
        raise RuntimeError(
            f"Catalog mismatch: {len(dramas)} FAISS records and "
            f"{len(catalog_rows)} PostgreSQL records"
        )

    rows_by_position = {row.catalog_index: row for row in catalog_rows}
    if set(rows_by_position) != set(range(len(dramas))):
        raise RuntimeError("PostgreSQL catalog positions do not match the FAISS index")

    for position, drama in enumerate(dramas):
        row = rows_by_position[position]
        if not row.poster_original_key or not row.poster_thumbnail_key:
            raise RuntimeError(f"Drama {row.id} is missing a Storage object path")
        if re.sub(r"\s+", " ", row.title).strip().casefold() != re.sub(
            r"\s+", " ", str(drama.get("Title", ""))
        ).strip().casefold():
            raise RuntimeError(
                f"Catalog title mismatch at position {position}: "
                f"{row.title!r} != {drama.get('Title')!r}"
            )

        original_url = storage_url(POSTER_BUCKET, row.poster_original_key)
        thumbnail_url = storage_url(POSTER_BUCKET, row.poster_thumbnail_key)
        drama.pop("image_url", None)
        drama.update(
            {
                "drama_id": row.id,
                "image_id": row.image_id,
                "watchers": float(row.watchers or 0),
                "poster_original_path": row.poster_original_key,
                "poster_thumbnail_path": row.poster_thumbnail_key,
                "poster_original_url": original_url,
                "poster_thumbnail_url": thumbnail_url,
                "Image": thumbnail_url,
            }
        )


attach_catalog_storage(metadata)
# The index's records have no writers: they come from the dataset it was built from.
_with_writers = attach_screenwriters(
    metadata,
    [Path(INDEX_DIR) / "dataset.csv", PROJECT_DIR / "data" / "final" / "kdrama_dataset.csv"],
)
logger.info(f"Screenwriters attached to {_with_writers} dramas.")


def _title_key(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


DRAMAS_BY_TITLE: dict[str, list[dict]] = {}
for _drama in metadata:
    DRAMAS_BY_TITLE.setdefault(_title_key(_drama.get("Title")), []).append(_drama)
logger.info(f"Posters: {len(metadata)} PostgreSQL mappings attached from Supabase Storage.")

titles = [m["Title"] for m in metadata]
corpus = [
    f"{m.get('Title', '')} {m.get('Genre', '')} {m.get('Description', '')} {m.get('Cast', '')}"
    for m in metadata
]
# Using BM25Plus for better performance (improved IDF handling)
bm25 = BM25Plus([doc.split() for doc in corpus])

logger.info(f"Loaded {len(metadata)} dramas successfully.")

# ======================================================
# STAGE 1.5 — INITIALIZE PHASE 1 ENHANCEMENTS
# ======================================================
logger.info("Stage 1.5: Initializing Phase 1 enhancements...")
query_analyzer = QueryAnalyzer()
query_analyzer.set_known_actors(
    member for m in metadata for member in str(m.get("Cast", "") or "").split(",")
)
CAST_CREDITS = Counter(
    member.strip()
    for m in metadata
    for member in str(m.get("Cast", "") or "").split(",")
    if member.strip()
)
analytics_tracker = get_tracker()
logger.info("✓ Query analyzer and analytics tracker initialized.")

# ======================================================
# STAGE 2 — LOAD OPTIONAL RERANKER
# ======================================================
try:
    logger.info("Stage 2: Loading cross-encoder reranker...")
    logger.info(f"   {CROSS_ENCODER_MODEL} ({cross_encoder_reason})")
    # A reranker trained by step 5 records the text length it learned on.
    reranker_settings_path = Path(CROSS_ENCODER_MODEL) / "seoulmate_reranker.json"
    reranker_max_length = None
    if reranker_settings_path.exists():
        reranker_max_length = json.loads(reranker_settings_path.read_text())["max_length"]
    reranker = CrossEncoder(CROSS_ENCODER_MODEL, max_length=reranker_max_length)
    use_reranker = True
    logger.info("Cross-encoder reranker loaded successfully.")
except Exception as e:
    reranker = None
    use_reranker = False
    logger.warning(f"Could not load reranker ({e}). Continuing without it.")

RERANK_MODE = os.environ.get("SEOULMATE_RERANK", "off").strip().lower()
RERANK_DEPTH = int(os.environ.get("SEOULMATE_RERANK_DEPTH", "20"))
RERANK_KEEP_TOP = int(os.environ.get("SEOULMATE_RERANK_KEEP_TOP", "3"))
# How much the reranker's order counts against the search's own order in blend mode.
RERANK_BLEND_WEIGHT = float(os.environ.get("SEOULMATE_RERANK_BLEND_WEIGHT", "0.5"))
# Searches the reranker leaves alone: "curated_tags" (trope and actor searches, and
# curated genre/theme/phrase searches unless a tag matched too), "curated" (those
# even with a tag match), "tropes", "matched" (any match at all) or "none".
RERANK_SKIP = os.environ.get("SEOULMATE_RERANK_SKIP", "curated_tags").strip().lower()
TAG_PRIOR_MODE = os.environ.get("SEOULMATE_TAG_PRIORS", "on").strip().lower()
SEMANTIC_TAG_MODE = os.environ.get("SEOULMATE_SEMANTIC_TAGS", "on").strip().lower()


# ======================================================
# STAGE 3 — HELPER FUNCTIONS
# ======================================================
def fuzzy_match_title(user_input: str, threshold=70):
    """Handle typos and near matches using fuzzy logic."""
    match, score, _ = process.extractOne(user_input, titles, scorer=fuzz.WRatio)
    if score >= threshold:
        return match, score
    return None, score


QUERY_INTENT_PRIORS = {}
GENERIC_QUALITY_QUERY_PATTERNS = []
QUALITY_BROWSE_PRIOR_TITLES = []
SPECIAL_TITLE_TERMS = []
THEME_GENRE_COMBO_PRIORS = {}
QUERY_COMBO_PRIORS = {}
RECENT_DRAMA_PRIOR_TITLES = []
BROAD_TITLE_NOISE = set()


def is_generic_quality_query(query: str) -> bool:
    query_text = query.lower().strip()
    return any(re.search(pattern, query_text) for pattern in GENERIC_QUALITY_QUERY_PATTERNS)


def drama_quality_score(drama):
    try:
        rating = float(drama.get("rating_value", drama.get("score", 0)) or 0)
    except Exception:
        rating = 0.0
    try:
        watchers = float(str(drama.get("watchers", 0)).replace(",", "") or 0)
    except Exception:
        watchers = 0.0
    try:
        popularity = float(str(drama.get("popularity", 0)).replace(",", "") or 0)
    except Exception:
        popularity = 0.0
    watcher_bonus = min(watchers / 100000.0, 1.0)
    popularity_bonus = min(popularity / 100.0, 0.5) if popularity else 0.0
    return rating + watcher_bonus + popularity_bonus


def is_special_or_meta_title(drama):
    # Title/genre only: descriptions of real dramas often say "special" or "behind"
    if "documentary" in str(drama.get("Genre", "")).lower():
        return True
    title = str(drama.get("Title", "")).lower()
    return any(
        re.search(rf"\b{re.escape(term)}\b", title)
        for term in SPECIAL_TITLE_TERMS + ["sp"]
    )


def resolve_typo_title(user_input: str, candidates, threshold=74):
    candidate_titles = [m["Title"] for m in candidates]
    if not candidate_titles:
        return None, None
    match, score, _ = process.extractOne(
        user_input, candidate_titles, scorer=fuzz.token_set_ratio
    )
    if match and score >= threshold:
        drama = next((m for m in candidates if m["Title"] == match), None)
        return drama, f"typo:{score:.1f}"
    return None, None


@lru_cache(maxsize=128)
def cached_encode(text: str, mode: str = "query"):
    """Cached embedding generation for speed.

    mode is "query" for genuine user search text, or "passage" for drama-metadata
    text being embedded for document-to-document comparison (e.g. title-similarity
    mode, similar_to). Only affects encoding when the loaded model is E5-family,
    which requires this prefix convention for correct asymmetric retrieval.
    """
    encode_text = f"{mode}: {text}" if IS_E5_MODEL else text
    emb = model.encode([encode_text], convert_to_numpy=True)
    faiss.normalize_L2(emb)
    return emb


# Cache for search results (query + filters -> results)
_result_cache = {}
_cache_max_size = 200
_cache_ttl = 300  # 5 minutes
_cache_version = "search-ranking-v3"


def load_generated_index(filename: str, default=None):
    path = os.path.join(GENERATED_INDEX_DIR, filename)
    if default is None:
        default = {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        logger.info(f"Loaded generated index: {filename} ({len(data)} keys)")
        return data
    except FileNotFoundError:
        logger.info(f"Generated index missing: {filename}; using fallback data.")
        return default
    except Exception as exc:
        logger.warning(f"Could not load generated index {filename}: {exc}")
        return default


def merge_title_indexes(generated, curated):
    merged = {key: value[:] for key, value in generated.items()}
    for key, titles in curated.items():
        current = merged.setdefault(key, [])
        for title in titles:
            if title not in current:
                current.insert(0, title)
    return merged


def combo_prior_keys(priors):
    return {
        tuple(part.strip() for part in key.split("|")): titles
        for key, titles in priors.items()
    }


def load_ranking_config(filename: str):
    path = os.path.join(RANKING_CONFIG_DIR, filename)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read().strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            decoder = json.JSONDecoder()
            data = {}
            cursor = 0
            while cursor < len(text):
                while cursor < len(text) and text[cursor].isspace():
                    cursor += 1
                if cursor >= len(text):
                    break
                if text[cursor] != "{":
                    cursor += 1
                    continue
                parsed, cursor = decoder.raw_decode(text, cursor)
                if isinstance(parsed, dict):
                    merge_prior_maps(data, parsed)
        logger.info(f"Loaded ranking config: {filename}")
        return data
    except FileNotFoundError:
        logger.info(f"Ranking config missing: {filename}; using empty priors.")
        return {}
    except Exception as exc:
        logger.warning(f"Could not load ranking config {filename}: {exc}")
        return {}


def merge_prior_maps(target, incoming):
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            merge_prior_maps(target[key], value)
        elif isinstance(value, list) and isinstance(target.get(key), list):
            for item in value:
                if item not in target[key]:
                    target[key].append(item)
        else:
            target[key] = value
    return target


def load_prior_weights(defaults):
    """Load ranking weights, with optional JSON env override for experiments."""
    weights = defaults.copy()
    override = os.environ.get("SEOULMATE_PRIOR_WEIGHTS")
    if not override:
        return weights
    try:
        weights.update(json.loads(override))
        logger.info(f"Loaded ranking weight override: {weights}")
    except Exception as exc:
        logger.warning(f"Could not parse SEOULMATE_PRIOR_WEIGHTS: {exc}")
    return weights


GENERATED_TITLE_ALIASES = load_generated_index("title_aliases.json")
QUERY_INTENT_PRIORS = load_ranking_config("query_intent_priors.json")
GENERIC_QUALITY_QUERY_PATTERNS = QUERY_INTENT_PRIORS.get(
    "generic_quality_query_patterns", []
)
QUALITY_BROWSE_PRIOR_TITLES = QUERY_INTENT_PRIORS.get(
    "quality_browse_prior_titles", []
)
SPECIAL_TITLE_TERMS = QUERY_INTENT_PRIORS.get("special_title_terms", [])
THEME_GENRE_COMBO_PRIORS = combo_prior_keys(
    QUERY_INTENT_PRIORS.get("theme_genre_combo_priors", {})
)
QUERY_COMBO_PRIORS = QUERY_INTENT_PRIORS.get("query_combo_priors", {})
RECENT_DRAMA_PRIOR_TITLES = QUERY_INTENT_PRIORS.get(
    "recent_drama_prior_titles", []
)
BROAD_TITLE_NOISE = {
    title.lower() for title in QUERY_INTENT_PRIORS.get("broad_title_noise", [])
}
GENERATED_ACTOR_INDEX = load_generated_index("actor_index.json")
GENERATED_CALIBRATED_ACTOR_INDEX = load_generated_index("calibrated_actor_index.json")
GENERATED_GENRE_INDEX = load_generated_index("genre_index.json")
GENERATED_CALIBRATED_GENRE_INDEX = load_generated_index("calibrated_genre_index.json")
GENERATED_CALIBRATED_GENRE_COMBO_INDEX = load_generated_index(
    "calibrated_genre_combo_index.json"
)
GENERATED_THEME_INDEX = load_generated_index("theme_index.json")
GENERATED_CALIBRATED_THEME_INDEX = load_generated_index("calibrated_theme_index.json")
GENERATED_KEYWORD_INDEX = load_generated_index("keyword_index.json")
GENERATED_CALIBRATED_KEYWORD_INDEX = load_generated_index("calibrated_keyword_index.json")

TITLE_ALIASES = GENERATED_TITLE_ALIASES | QUERY_INTENT_PRIORS.get(
    "manual_title_aliases", {}
)


def fold_title(name: str) -> str:
    """Lowercase, strip accents and punctuation: 'Twenty-Five Twenty-One' -> 'twentyfivetwentyone'."""
    name = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", name.lower())


def build_canonical_title_map(dramas, aliases):
    """Map alternate names used in curated configs (e.g. 'Misaeng') to dataset titles.

    Sources, in priority order: manual/generated title aliases, the dataset's
    'Also Known As' names, then title variants (punctuation-folded, either side of
    a colon, with/without a leading 'The'). A name is only mapped when it points
    to exactly one drama.
    """
    exact = {fold_title(m["Title"]): m["Title"] for m in dramas}
    mapping = {}

    def add_unique(groups):
        for key, values in groups.items():
            if key and key not in exact and key not in mapping and len(set(values)) == 1:
                mapping[key] = values[0]

    for alias, target in aliases.items():
        if fold_title(target) in exact:
            add_unique({fold_title(alias): [exact[fold_title(target)]]})

    aka = defaultdict(list)
    for m in dramas:
        for name in str(m.get("Also Known As", "") or "").split(","):
            aka[fold_title(name)].append(m["Title"])
    add_unique(aka)

    variants = defaultdict(list)
    for title in exact.values():
        for part in title.split(":"):
            variants[fold_title(part)].append(title)
            variants[fold_title(re.sub(r"^\s*the\s+", "", part, flags=re.I))].append(title)
    add_unique(variants)
    return exact, mapping


CANONICAL_EXACT_TITLES, CANONICAL_TITLE_MAP = build_canonical_title_map(metadata, TITLE_ALIASES)
CANONICAL_LOWER_TITLES = {m["Title"].lower(): m["Title"] for m in metadata}
query_analyzer.set_stage_names(CAST_CREDITS, [*CANONICAL_LOWER_TITLES, *TITLE_ALIASES])


def _watchers(drama) -> float:
    try:
        return float(str(drama.get("watchers", 0)).replace(",", "") or 0)
    except Exception:
        return 0.0


def _build_typo_names():
    """Folded titles plus curated nicknames ('goblin'), each with its drama."""
    by_title = {m["Title"].lower(): m for m in metadata if m.get("Title")}
    names = [(m["Title"], False, m) for m in by_title.values()]
    for alias, target in TITLE_ALIASES.items():
        drama = by_title.get(str(target).lower())
        if drama and len(fold_title(alias)) >= 5:
            names.append((alias, True, drama))
    return [
        (fold_title(name), title_words(name), is_alias, drama)
        for name, is_alias, drama in names
        if fold_title(name)
    ]


def title_words(name: str) -> list[str]:
    """Folded words of a name: 'Chilling Romance' -> ['chilling', 'romance']."""
    return [word for word in (fold_title(part) for part in str(name).split()) if word]


def word_typos_ok(query_words: list[str], name_words: list[str]) -> bool:
    """With the same word count, every word must be a plausible typo on its own:
    'healing romance' is not 'Chilling Romance' (3 edits in one word)."""
    if len(query_words) != len(name_words) or len(query_words) < 2:
        return True
    for query_word, name_word in zip(query_words, name_words):
        allowed = 1 if max(len(query_word), len(name_word)) <= 7 else 2
        if OSA.distance(query_word, name_word, score_cutoff=allowed) > allowed:
            return False
    return True


TYPO_NAMES = _build_typo_names()


def resolve_spelling_typo(user_input: str):
    """Match a misspelled title (issue #7): 'goblinn', 'squid gmae', 'skycastle'.

    Compares letters and digits only, so spacing and punctuation don't count.
    Allowed typos (a swapped letter pair counts as one): 1 for 5-7 characters,
    2 for 8-12, 3 for longer. A long enough start of a real title also counts
    ('crash lading' -> Crash Landing on You). Not typos: a plural 's' alone
    ('ghosts' is a topic, not the drama Ghost) and a word inside a longer name
    ('school' -> School 2015). Ties go to real titles over nicknames, then to
    the most-watched drama.
    """
    if set(re.findall(r"[a-z]+", user_input.lower())) <= TAG_PHRASE_STOPWORDS:
        return None, None  # "family mystery" is two genres, not Family Matters
    query = fold_title(user_input)
    if len(query) < 5 or not re.search(r"[a-z]", query):
        return None, None
    allowed = 1 if len(query) <= 7 else 2 if len(query) <= 12 else 3
    query_words = title_words(user_input)
    best = None
    for compact, name_words, is_alias, drama in TYPO_NAMES:
        if len(compact) < len(query) - allowed or query == compact + "s":
            continue
        long_start = not is_alias and len(query) >= 10 and len(query) >= 0.6 * len(compact)
        # Part of a name is not a typo: 'school' -> 'School 6', 'detective' -> 'Dr. Detective'
        if query != compact and query in compact and not long_start:
            continue
        distance = OSA.distance(query, compact, score_cutoff=allowed)
        prefix = False
        if distance > allowed and long_start:
            distance = OSA.distance(query, compact[: len(query)], score_cutoff=allowed)
            prefix = True
        if distance > allowed:
            continue
        if not prefix and distance > 1 and not word_typos_ok(query_words, name_words):
            continue
        key = (distance, prefix, is_alias, -_watchers(drama))
        if best is None or key < best[0]:
            best = (key, drama)
    if not best:
        return None, None
    (distance, prefix, _, _), drama = best
    return drama, f"typo:{'prefix-' if prefix else ''}edits{distance}"


def canonical_title(name: str) -> str:
    """Dataset title for a curated-config name; returns the name unchanged if unknown."""
    exact = CANONICAL_LOWER_TITLES.get(str(name).strip().lower())
    if exact:
        return exact
    key = fold_title(name)
    for candidate in (key, f"the{key}", re.sub(r"^the", "", key)):
        if candidate in CANONICAL_EXACT_TITLES:
            return CANONICAL_EXACT_TITLES[candidate]
        if candidate in CANONICAL_TITLE_MAP:
            return CANONICAL_TITLE_MAP[candidate]
    return name

CURATED_PRIORS = load_ranking_config("curated_priors.json")
GENRE_PRIOR_SOURCE = os.environ.get(
    "SEOULMATE_GENRE_PRIOR_SOURCE",
    CURATED_PRIORS.get("genre_prior_source", "curated"),
)
ACTOR_PRIOR_SOURCE = os.environ.get(
    "SEOULMATE_ACTOR_PRIOR_SOURCE",
    CURATED_PRIORS.get("actor_prior_source", "curated"),
)
THEME_PRIOR_SOURCE = os.environ.get(
    "SEOULMATE_THEME_PRIOR_SOURCE",
    CURATED_PRIORS.get("theme_prior_source", "curated"),
)
PRIOR_WEIGHTS = load_prior_weights(
    CURATED_PRIORS.get(
        "weights",
        {
            "genre_combo": 2.55,
            "genre": 2.2,
            "theme_combo": 3.1,
            "theme": 2.4,
            "actor": 2.35,
            "keyword": 2.0,
            "generated_actor": 0.0,
            "generated_genre": 0.0,
            "generated_theme": 0.0,
            "generated_cap": 1.0,
            "hybrid_genre_combo": 0.95,
            "hybrid_genre": 0.75,
            "hybrid_actor": 1.0,
            "hybrid_theme_combo": 1.15,
            "hybrid_theme": 0.3,
            "fallback_genre_combo": 0.85,
            "fallback_genre": 0.65,
            "fallback_theme": 0.8,
        },
    )
)
THEME_PRIOR_TITLES = CURATED_PRIORS.get("theme_priors", {})
THEME_COMBINATION_PRIOR_TITLES = combo_prior_keys(
    CURATED_PRIORS.get("theme_combo_priors", {})
)
GENRE_PRIOR_TITLES = CURATED_PRIORS.get("genre_priors", {})
GENRE_COMBINATION_PRIOR_TITLES = combo_prior_keys(
    CURATED_PRIORS.get("genre_combo_priors", {})
)
ACTOR_PRIOR_TITLES = CURATED_PRIORS.get("actor_priors", {})
EXTRA_PRIOR_CONFIGS = {
    "mood": load_ranking_config("mood_priors.json"),
    "relationship": load_ranking_config("relationships_priors.json"),
    "setting": load_ranking_config("setting_priors.json"),
    "occupation": load_ranking_config("ocupation_priors.json"),
    "character": load_ranking_config("character_archtype_priors.json"),
    "ending": load_ranking_config("ending_priors.json"),
    "episode_count": load_ranking_config("episode_count_priors.json"),
    "release_year": load_ranking_config("release_year_prior.json"),
    "metadata": load_ranking_config("metadata_priors.json"),
}
ENDING_PHRASES = set(EXTRA_PRIOR_CONFIGS["ending"])
SPECIFIC_EXTRA_PRIOR_CATEGORIES = {
    "occupation",
    "setting",
    "relationship",
    "character",
    "ending",
    "episode_count",
}
DEFAULT_SIMILAR_TITLE_PRIORS = {
    "Crash Landing on You": [
        "King2Hearts",
        "Descendants of the Sun",
        "My Love from the Star",
        "The Legend of the Blue Sea",
        "Mr. Sunshine",
        "My Military Valentine",
    ],
    "Guardian: The Lonely and Great God": [
        "Hotel del Luna",
        "My Love from the Star",
        "The Master's Sun",
        "My Demon",
        "Kiss Goblin",
        "The Atypical Family",
    ],
    "Business Proposal": [
        "What's Wrong with Secretary Kim",
        "King the Land",
        "Her Private Life",
        "Touch Your Heart",
        "Fated to Love You",
        "The Greatest Love",
    ],
}
SIMILAR_TITLE_PRIORS = (
    DEFAULT_SIMILAR_TITLE_PRIORS
    | CURATED_PRIORS.get("similar_title_priors", {})
    | QUERY_INTENT_PRIORS.get("similar_title_priors", {})
)
SIMILAR_TITLE_PRIORS_NORMALIZED = {
    canonical_title(key).strip().lower(): value for key, value in SIMILAR_TITLE_PRIORS.items()
}

GENERATED_QUERY_PROFILES = [
    {
        "name": "medical_drama",
        "query_terms": ["medical", "doctor", "hospital"],
        "required_genres": ["medical"],
        "focus_terms": ["hospital", "doctor", "surgeon", "resident", "medical"],
        "penalty_terms": ["action", "fantasy"],
        "boost": 2.05,
        "limit": 8,
    },
    {
        "name": "thriller",
        "query_terms": ["thriller"],
        "required_genres": ["thriller"],
        "focus_terms": ["thriller", "mystery", "suspense", "survival", "game"],
        "penalty_terms": ["romance", "comedy", "youth"],
        "boost": 1.95,
        "limit": 8,
    },
    {
        "name": "zombie_drama",
        "query_terms": ["zombie"],
        "required_genres": ["thriller"],
        "focus_terms": ["zombie", "infected", "infection", "survival", "horror"],
        "penalty_terms": ["revenge", "romance", "comedy"],
        "boost": 2.15,
        "limit": 8,
    },
    {
        "name": "historical",
        "query_terms": ["historical", "sageuk", "royal"],
        "required_genres": ["historical"],
        "focus_terms": ["historical", "king", "queen", "royal", "palace", "joseon"],
        "penalty_terms": ["fantasy", "cooking", "time travel"],
        "boost": 2.0,
        "limit": 8,
    },
    {
        "name": "school_drama",
        "query_terms": ["school", "student", "youth"],
        "required_genres": ["youth"],
        "focus_terms": ["school", "student", "high school", "class", "campus"],
        "penalty_terms": ["action", "gangster", "thriller"],
        "boost": 2.0,
        "limit": 8,
    },
    {
        "name": "romantic_comedy",
        "query_terms": ["romantic comedy", "romcom"],
        "required_genres": ["romance", "comedy"],
        "focus_terms": ["romantic comedy", "romance", "comedy", "office", "secretary"],
        "penalty_terms": ["fantasy", "historical", "melodrama"],
        "boost": 2.0,
        "limit": 8,
    },
    {
        "name": "office_romance",
        "query_terms": ["office romance", "workplace romance"],
        "required_genres": ["romance"],
        "focus_terms": ["office", "workplace", "company", "secretary", "business"],
        "penalty_terms": ["fantasy", "historical", "sports"],
        "boost": 1.95,
        "limit": 8,
    },
    {
        "name": "legal_drama",
        "query_terms": ["legal", "law", "lawyer", "courtroom"],
        "required_genres": ["law"],
        "focus_terms": ["law", "lawyer", "attorney", "court", "prosecutor", "legal"],
        "penalty_terms": ["doctor", "medical", "fantasy"],
        "boost": 1.95,
        "limit": 8,
    },
]

KEYWORD_FILTER_EXPANSIONS = {
    "healing": ["healing", "comfort", "slice of life"],
    "time travel": ["time travel", "time slip", "time loop", "time manipulation"],
    "strong female lead": ["strong female lead", "badass female lead", "smart female lead"],
    "smart female lead": ["smart female lead", "strong female lead"],
    "smart male lead": ["smart male lead", "genius male lead"],
    "slow burn romance": ["slow burn romance", "slow romance", "slow burn"],
    "contract marriage": [
        "contract marriage",
        "contract relationship",
        "marriage of convenience",
        "fake relationship",
    ],
    "marriage of convenience": [
        "marriage of convenience",
        "contract relationship",
        "contract marriage",
    ],
    "contract relationship": [
        "contract relationship",
        "contract marriage",
        "marriage of convenience",
        "fake relationship",
    ],
    "school bullying": ["school bullying", "bullying", "school violence"],
    "revenge": ["revenge", "vengeance", "payback"],
    "doctor": ["doctor", "doctor male lead", "doctor female lead", "hospital setting"],
    "hospital": ["hospital", "hospital setting", "doctor"],
    "lawyer": ["lawyer", "attorney", "courtroom setting"],
}


def keyword_filter_terms(keyword_query: str) -> list[str]:
    query = normalized_text = re.sub(r"\s+", " ", keyword_query.lower().strip())
    terms = [normalized_text]
    for key, expansions in KEYWORD_FILTER_EXPANSIONS.items():
        if key in query:
            terms.extend(expansions)
    return list(dict.fromkeys(term for term in terms if term))


def keyword_generated_fallback_titles(keyword_query: str) -> set[str]:
    fallback_titles = set()
    for term in keyword_filter_terms(keyword_query):
        for title in GENERATED_CALIBRATED_KEYWORD_INDEX.get(term, [])[:40]:
            fallback_titles.add(title.lower())
    return fallback_titles


def keyword_prior_titles(keyword_query: str) -> list[str]:
    title_scores = {}
    for key_order, term in enumerate(keyword_filter_terms(keyword_query)):
        for rank, title in enumerate(
            GENERATED_CALIBRATED_KEYWORD_INDEX.get(term, [])[:40], start=1
        ):
            title_key = title.lower()
            if title_key not in title_scores:
                title_scores[title_key] = {
                    "title": title,
                    "best_rank": rank,
                    "rank_sum": 0,
                    "key_order": key_order,
                    "overlap": 0,
                }
            score = title_scores[title_key]
            score["best_rank"] = min(score["best_rank"], rank)
            score["rank_sum"] += rank
            score["key_order"] = min(score["key_order"], key_order)
            score["overlap"] += 1

    return [
        item["title"]
        for item in sorted(
            title_scores.values(),
            key=lambda item: (
                -item["overlap"],
                item["best_rank"],
                item["rank_sum"],
                item["key_order"],
                item["title"],
            ),
        )
    ]


def flatten_prior_config(config):
    flattened = {}
    for key, value in config.items():
        if isinstance(value, dict):
            merge_prior_maps(flattened, flatten_prior_config(value))
        elif isinstance(value, list):
            flattened[key] = value
    return flattened


def query_matches_prior_term(query_text, term):
    """Whole-word match with plural tolerance ('police officers' matches 'Police
    Officer', but 'officers' no longer matches 'Office' nor 'ghost' 'Host')."""
    query_words = [tag_word_stem(w) for w in re.findall(r"[a-z0-9]+", query_text.lower())]
    term_parts = [tag_word_stem(w) for w in re.findall(r"[a-z0-9]+", term.lower())]
    if not term_parts:
        return False
    if f" {' '.join(term_parts)} " in f" {' '.join(query_words)} ":
        return True
    return len(term_parts) > 1 and set(term_parts) <= set(query_words)


def extra_prior_matches(query_text):
    matches = []
    for category, config in EXTRA_PRIOR_CONFIGS.items():
        for term, prior_titles in flatten_prior_config(config).items():
            if query_matches_prior_term(query_text, term):
                matches.append((category, term, prior_titles))
    return matches

def get_cache_key(title, top_n, genre, filters_dict):
    """Generate cache key from query parameters"""
    filter_str = json.dumps(filters_dict, sort_keys=True, default=str)
    return f"{_cache_version}_{title}_{top_n}_{filter_str}"


def get_cached_result(cache_key):
    """Get result from cache if exists and not expired"""
    # Requests run in parallel threads: read and drop with get/pop, never check-then-index.
    entry = _result_cache.get(cache_key)
    if entry is None:
        return None
    result, timestamp = entry
    if time.time() - timestamp < _cache_ttl:
        return result
    _result_cache.pop(cache_key, None)
    return None


def cache_result(cache_key, result):
    """Cache result with timestamp"""
    # Simple LRU: remove oldest if cache is full
    if len(_result_cache) >= _cache_max_size:
        entries = list(_result_cache.items())
        if entries:
            oldest_key = min(entries, key=lambda item: item[1][1])[0]
            _result_cache.pop(oldest_key, None)
    _result_cache[cache_key] = (result, time.time())


def add_prior_title_boosts(
    combined_scores, filtered_metadata, prior_titles, boost, decay=0.03
):
    """Add or increase scores for curated high-signal matches."""
    title_lookup = {m.get("Title", "").lower(): m for m in filtered_metadata}
    for rank, prior_title in enumerate(prior_titles):
        drama = title_lookup.get(canonical_title(prior_title).lower())
        if not drama:
            continue
        title_key = drama["Title"]
        current = combined_scores.get(title_key, 0.0)
        ranked_boost = boost - (rank * decay)
        combined_scores[title_key] = max(current, ranked_boost)


def generated_profile_matches(profile, query, detected_genres):
    query_lower = query.lower()
    detected_genre_set = {genre.lower() for genre in detected_genres}
    if not any(term in query_lower for term in profile["query_terms"]):
        return False
    return set(profile["required_genres"]).issubset(detected_genre_set)


def generated_profile_title_score(drama, profile):
    searchable_text = " ".join(
        str(drama.get(field, ""))
        for field in ["Title", "Genre", "Description", "keywords"]
    ).lower()
    genre_text = str(drama.get("Genre", "")).lower()

    focus_score = sum(term in searchable_text for term in profile["focus_terms"])
    penalty_score = sum(term in searchable_text for term in profile["penalty_terms"])
    required_score = sum(
        required in genre_text for required in profile["required_genres"]
    )
    try:
        rating = float(drama.get("rating_value", 0))
    except (TypeError, ValueError):
        rating = 0.0
    try:
        episodes = int(float(drama.get("episodes", 0)))
    except (TypeError, ValueError):
        episodes = 0
    episode_score = 1 if 8 <= episodes <= 24 else 0
    return (required_score, focus_score, episode_score, rating, -penalty_score)


def apply_generated_query_profile_boosts(
    combined_scores, filtered_metadata, query, detected_genres
):
    if not GENRE_PRIOR_SOURCE.startswith("calibrated_generated"):
        return
    if os.environ.get("SEOULMATE_ENABLE_QUERY_PROFILES", "0") != "1":
        return

    for profile in GENERATED_QUERY_PROFILES:
        if not generated_profile_matches(profile, query, detected_genres):
            continue
        candidates = sorted(
            filtered_metadata,
            key=lambda drama: generated_profile_title_score(drama, profile),
            reverse=True,
        )[: profile["limit"]]
        for rank, drama in enumerate(candidates):
            title_key = drama.get("Title")
            if not title_key:
                continue
            score = generated_profile_title_score(drama, profile)
            if score[0] == 0 or score[1] == 0:
                continue
            current = combined_scores.get(title_key, 0.0)
            ranked_boost = profile["boost"] - (rank * 0.035)
            combined_scores[title_key] = max(current, ranked_boost)
        logger.debug(f"Generated query profile applied: {profile['name']}")


def resolve_title_alias(user_input: str, candidates):
    """Resolve common public titles that differ from dataset titles."""
    canonical_title = TITLE_ALIASES.get(user_input.lower().strip())
    if not canonical_title:
        return None
    return next(
        (m for m in candidates if m.get("Title", "").lower() == canonical_title.lower()),
        None,
    )


def resolve_title(user_input: str, candidates, fuzzy_threshold=90):
    """Resolve exact, alias, or high-confidence fuzzy title against candidates."""
    normalized = user_input.lower().strip()
    exact_match = next(
        (m for m in candidates if m.get("Title", "").lower() == normalized), None
    )
    if exact_match:
        return exact_match, "exact"

    alias_match = resolve_title_alias(user_input, candidates)
    if alias_match:
        return alias_match, "alias"

    candidate_titles = [m.get("Title", "") for m in candidates if m.get("Title")]
    if candidate_titles:
        match, score, _ = process.extractOne(
            user_input, candidate_titles, scorer=fuzz.WRatio
        )
        if match and score >= fuzzy_threshold:
            return (
                next((m for m in candidates if m.get("Title") == match), None),
                f"fuzzy:{score:.1f}",
            )

    return None, None


def extract_similar_to_title(query: str, candidates):
    """(title, how it was found, twist) for phrases such as 'like Goblin but funny'."""
    patterns = [
        r"(?:something\s+)?(?:like|similar to|same as|shows like|dramas like|more like)\s+(.+)",
        r"(.+)\s+(?:similar|vibes|vibe)$",
    ]
    for pattern in patterns:
        match = re.search(pattern, query, re.IGNORECASE)
        if not match:
            continue
        raw_title = re.sub(r"\b(?:drama|kdrama|k-drama|show|series)\b", "", match.group(1), flags=re.IGNORECASE)
        raw_title = raw_title.strip(" .!?")
        if not raw_title:
            continue
        # The whole text may be the title ("Thirty but Seventeen"); else cut at "but".
        splits = twist_splits(raw_title)
        if splits and not (
            resolve_title(raw_title, candidates, fuzzy_threshold=101)[0]
            or resolve_spelling_typo(raw_title)[0]
        ):
            for name, twist in splits:
                resolved, source = resolve_title(name, candidates, fuzzy_threshold=82)
                if resolved:
                    return resolved.get("Title"), source, plain_twist(twist)
        resolved, source = resolve_title(raw_title, candidates, fuzzy_threshold=82)
        if resolved:
            return resolved.get("Title"), source, ""
    # "Goblin but historical", without "like"
    for name, twist in twist_splits(query) if re.search(r"\bbut\b", query, re.I) else []:
        if exact_title(name) and not exact_title(query):
            return exact_title(name), "exact", plain_twist(twist)
    seen, twist = seen_title(query, exact_title)
    if seen:
        return seen, "seen", twist
    return None, None, ""


def exact_title(words: str):
    """The catalog title for exactly these words or a curated nickname ("goblin").
    A genre name is not one: "I loved romance" is not about the drama Romance."""
    words = words.lower()
    if words in TAG_PHRASE_STOPWORDS:
        return None
    alias = QUERY_INTENT_PRIORS.get("manual_title_aliases", {}).get(words)
    if len(words.split()) > 1:
        alias = alias or TITLE_ALIASES.get(words)
    return CANONICAL_LOWER_TITLES.get(words) or CANONICAL_LOWER_TITLES.get(str(alias).lower())


def find_franchise(query: str):
    """The dramas of a series named as one ("Reply series", "reply"), oldest first."""
    asked = SERIES.match(query.strip()) or ALL_OF.match(query.strip())
    if asked and asked.re is ALL_OF and query_analyzer.analyze(asked.group("name"))["entities"]["genres"]:
        return []  # "all school dramas" is a topic
    name = asked.group("name") if asked else query
    if not asked and (
        exact_title(name) or query_analyzer.analyze(name)["entities"]["genres"] or not name.isascii()
    ):
        return []
    group = FRANCHISES.get(fold_title(name), [])
    return group if len(group) >= (2 if asked else 3) else []


def drama_aired_years(drama):
    aired = str(drama.get("Release Years", drama.get("aired", "")) or "")
    return [int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", aired)]


def drama_aired_in_year(drama, year):
    """True if `year` falls within the drama's aired range, e.g. 'Dec 10, 2019 - Jan 11, 2020'."""
    years = drama_aired_years(drama)
    return bool(years) and min(years) <= year <= max(years)


# "reply 1988", "school 2015": in a search these years are part of a title.
TITLE_YEARS = frozenset(
    pair
    for drama in metadata
    for pair in re.findall(r"[^\W\d_]+ (?:19|20)\d{2}\b", str(drama.get("Title", "")).lower())
)


def closest_to_limit(candidates, distance, size=40):
    """The candidates nearest to a year or episode limit nothing met exactly."""
    ranked = sorted(candidates, key=distance)
    if len(ranked) <= size:
        return ranked
    cutoff = distance(ranked[size - 1])
    return [d for d in ranked if distance(d) <= cutoff]


# An underrated drama: rated well, seen by fewer people than most well-known ones
# (half the catalog has over 10,000 watchers, a quarter over 28,000).
UNDERRATED_MIN_RATING = 8.0
UNDERRATED_MAX_WATCHERS = 30_000
LATER_SEASON_RE = re.compile(r"\b(?:season|part)\s*(?:[2-9]|\d\d)|\b[2-9]$", re.I)


def drama_rating(drama) -> float:
    try:
        return float(drama.get("rating_value") or 0)
    except (TypeError, ValueError):
        return 0.0


def is_underrated(drama):
    title = str(drama.get("Title", ""))
    # "Mouse: The Predator" is an extra edition of Mouse.
    extra_edition = ":" in title and title.split(":")[0].strip().lower() in CANONICAL_LOWER_TITLES
    return (
        drama_rating(drama) >= UNDERRATED_MIN_RATING
        and _watchers(drama) < UNDERRATED_MAX_WATCHERS
        # A later season is watched less than the first, not less known.
        and not LATER_SEASON_RE.search(title)
        and not extra_edition
        and not is_special_or_meta_title(drama)
    )


def is_upcoming(drama):
    """Starts after today, or has no air date in the catalog yet."""
    return not drama_aired_years(drama) or drama_start_date(drama) > datetime.now().toordinal()


# The page's "From" filter -> origins (see drama_origins)
ORIGIN_FILTERS = {"webtoon": ("webtoon", "manhwa"), "novel": ("novel", "web novel"), "true story": ("true story",)}


def limit_checks(limits, network_titles=frozenset()):
    """Limit name -> whether a drama meets it, for the limits a search names."""
    checks = {
        "years": lambda r: limits.year_distance(drama_aired_years(r)) == 0,
        "episodes": lambda r: limits.episode_distance(drama_episodes(r)) == 0,
        "rating": lambda r: limits.rating_fits(drama_rating(r)),
        "networks": lambda r: limits.network_fits(r.get("Network")) or r["Title"] in network_titles,
        "underrated": is_underrated,
        "upcoming": is_upcoming,
        "origins": lambda r: bool(drama_origins(r) & set(limits.origins)),
        "completed": has_ended,
    }
    return {name: checks[name] for name in limits.labels}


def genre_likeness(genre, other) -> float:
    """How much more often `other` appears on dramas of `genre` than on any drama: above 0
    for Thriller and Crime, below 0 for Thriller and Romance."""
    with_genre = [genres for genres in SIM_GENRES.values() if genre in genres]
    if genre == other or not with_genre:
        return 1.0 if genre == other else 0.0
    share = sum(other in genres for genres in with_genre) / len(with_genre)
    usual = sum(other in genres for genres in SIM_GENRES.values()) / len(SIM_GENRES)
    return (share - usual) / max(share, usual) if usual else 0.0


genre_likeness = lru_cache(maxsize=None)(genre_likeness)


def closest_to_genres(dramas, genres):
    """For a genre none of them has: the dramas whose own genres usually go with it first,
    and among equally close ones the best known ("Song Joong Ki thriller" -> Vincenzo)."""
    wanted = [g.lower() for g in genres if g != "Drama"]
    if not wanted:
        return dramas

    def closeness(drama):
        own = SIM_GENRES.get(drama["Title"], set()) - {"drama"}
        likeness = sum(genre_likeness(g, h) for g in wanted for h in own) / (len(wanted) * max(len(own), 1))
        return likeness + 0.3 * SIM_PRIOR.get(drama["Title"], 0.0)

    return sorted(dramas, key=closeness, reverse=True)


def fallback_plan(genres, limits, has_actors):
    """What to leave out of a search that matched nothing, least important first.

    Next to an actor the genre goes first ("Song Joong Ki thriller 2021" -> Vincenzo);
    otherwise the genre is the topic, so the year and episode count go before it.
    """
    limit_parts = list(limits.labels)
    genre_part = ["genres"] if genres else []
    parts = genre_part + limit_parts if has_actors else limit_parts + genre_part
    plan = [{part} for part in parts]
    plan += [set(pair) for pair in combinations(parts, 2)]
    if len(parts) > 2:
        plan.append(set(parts))
    return plan


def split_metadata_terms(value):
    return {
        part.strip().lower()
        for part in re.split(r"[,;/|]", str(value or ""))
        if part.strip()
    }


# Tags that describe production format rather than story, so they say nothing about similarity.
FORMAT_KEYWORDS = {
    "ai-generated content", "web release", "short length series", "filmed vertically",
    "adapted from a webtoon", "adapted from a web novel", "adapted from a novel", "remake",
}
def build_similarity_features(dramas):
    """Per-title genre/keyword sets, IDF weights and the candidate-only part of the score."""
    genre_sets = {m["Title"]: split_metadata_terms(m.get("Genre", "")) for m in dramas}
    keyword_sets = {
        m["Title"]: split_metadata_terms(m.get("keywords", "")) - FORMAT_KEYWORDS for m in dramas
    }
    idf = lambda doc_freq: {t: math.log(len(dramas) / (1 + n)) for t, n in doc_freq.items()}
    genre_idf = idf(Counter(g for s in genre_sets.values() for g in s))
    keyword_idf = idf(Counter(k for s in keyword_sets.values() for k in s))

    # `watchers` comes from PostgreSQL (per record, so same-title dramas differ).
    max_log_watchers = math.log1p(max((m.get("watchers", 0) for m in dramas), default=0)) or 1.0
    prior = {}
    for m in dramas:
        try:
            rating = float(m.get("rating_value", 0) or 0)
        except Exception:
            rating = 0.0
        popularity = math.log1p(m.get("watchers", 0)) / max_log_watchers
        prior[m["Title"]] = 0.5 * rating / 10.0 + 1.5 * popularity
    return genre_sets, keyword_sets, genre_idf, keyword_idf, prior


(
    SIM_GENRES,
    SIM_KEYWORDS,
    GENRE_IDF,
    KEYWORD_IDF,
    SIM_PRIOR,
) = build_similarity_features(metadata)
def lead_has_job(drama, tags) -> bool:
    """`tags` from lead_job(): {"judge female lead"}."""
    if tags & split_metadata_terms(drama.get("keywords", "")):
        return True
    return any(
        described_with_job(drama.get("Description"), job, role)
        for job, role in (tag.rsplit(" ", 2)[:2] for tag in tags)
    )


SPECIAL_TITLES = {m["Title"] for m in metadata if is_special_or_meta_title(m)}


# MyDramaList lists a drama's most defining tags first, so a tag near the top of both
# dramas' lists says more about similarity than one far down either list.
TAG_POSITION_DECAY = 0.1


def tag_position_weights(drama):
    tags = [t.strip().lower() for t in str(drama.get("keywords", "") or "").split(",") if t.strip()]
    tags = [t for t in tags if t not in FORMAT_KEYWORDS]
    weights = {}
    for rank, tag in enumerate(tags):
        weights.setdefault(tag, 1.0 / (1.0 + TAG_POSITION_DECAY * rank))
    return weights


SIM_TAG_WEIGHTS = {m["Title"]: tag_position_weights(m) for m in metadata}


def tag_position_overlap(seed_weights, candidate_weights):
    """Rarity- and position-weighted share of the seed's tags the candidate also has (1.0 for itself)."""
    total = sum(KEYWORD_IDF.get(t, 0.0) * w * w for t, w in seed_weights.items())
    if total <= 0:
        return 0.0
    shared = sum(
        KEYWORD_IDF.get(t, 0.0) * w * candidate_weights[t]
        for t, w in seed_weights.items()
        if t in candidate_weights
    )
    return shared / total


def tag_centrality_score(drama, tags, scale=5):
    """Watchers, discounted by how far down the drama's tag list the tag sits.

    MyDramaList lists a drama's tags by user votes, so an early tag is central to
    the story ('Death Game' is Squid Game's first tag). Ranking tagged dramas by
    watchers alone favoured hits that only touch the trope; this raised the
    18-query trope check offline from 62.2% to 66.7% P@5 (both halves improved).
    """
    keywords = [k.strip().lower() for k in str(drama.get("keywords", "")).split(",") if k.strip()]
    position = min((i for i, k in enumerate(keywords) if k in tags), default=len(keywords))
    return drama.get("watchers", 0) / (1 + position / scale)


def build_trope_priors(config, dramas):
    """Trope name -> (aliases, tagged titles most-watched first) from trope_priors.json.

    Putting the curated relationship priors first was tried: it helped "found
    family" but lowered the 18-query trope check from 63% to 56% Precision@5.
    """
    tropes = {}
    for name, spec in config.items():
        if not isinstance(spec, dict):
            continue
        tags = {t.lower() for t in spec.get("tags", [])}
        tagged = [
            m
            for m in dramas
            if tags & {k.strip().lower() for k in str(m.get("keywords", "")).split(",")}
        ]
        tagged.sort(key=lambda m: tag_centrality_score(m, tags), reverse=True)
        titles = [m["Title"] for m in tagged]
        # Optional "lead": titles that define the trope's wording go first
        # ("soul exchange" is Moon River's own description, issue #6).
        lead = [t for t in spec.get("lead", []) if t in titles]
        titles = lead + [t for t in titles if t not in lead]
        tropes[name] = ([a.lower() for a in spec.get("aliases", [name])], titles)
    return tropes


TROPE_PRIORS = build_trope_priors(load_ranking_config("trope_priors.json"), metadata)

# Words that make a tag about a role or a place rather than its subject:
# "Single Mother Female Lead" -> "single mother", "Hospital Setting" -> "hospital".
TAG_ROLE_WORDS = {"male", "female", "lead", "supporting", "character", "setting", "relationship", "s"}
# Tag phrases too vague to search by on their own, and genre names (handled as genres).
TAG_PHRASE_STOPWORDS = {
    "nice", "smart", "cold", "warm", "calm", "cheerful", "eccentric", "sassy", "naive",
    "childish", "mean", "arrogant", "aggressive", "possessive", "clingy", "jealous",
    "hardworking", "badass", "independent", "successful", "popular", "famous", "genius", "strong",
    "secret", "death", "multiple mains", "multiple couples", "slight romance",
    "character development", "drama", "romance", "comedy", "mystery", "thriller",
    "horror", "family", "crime", "youth", "life", "melodrama", "fantasy", "historical",
    "supernatural", "political", "psychological", "action", "sports", "music", "medical",
    "law", "business", "food", "military", "war", "sitcom", "adventure", "sci fi",
}
TAG_WORD_SYNONYMS = {"mom": "mother", "dad": "father", "cop": "police"}


def tag_word_stem(word):
    word = TAG_WORD_SYNONYMS.get(word, word)
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def build_tag_priors(dramas, min_dramas=5):
    """Searchable phrase -> (tags, rarity weight, tagged titles most-watched first).

    Generalizes trope_priors.json to every MyDramaList tag: a query containing
    all words of a tag's phrase ("romance between doctors" -> "doctor") boosts
    the dramas carrying that tag.
    """
    tagged = defaultdict(list)
    for m in dramas:
        for tag in split_metadata_terms(m.get("keywords", "")) - FORMAT_KEYWORDS:
            tagged[tag].append(m)
    phrases = {}
    for tag, members in tagged.items():
        if len(members) < min_dramas:
            continue
        words = [w for w in re.findall(r"[a-z0-9]+", tag) if w not in TAG_ROLE_WORDS]
        phrase = " ".join(words)
        if not phrase or phrase in TAG_PHRASE_STOPWORDS:
            continue
        entry = phrases.setdefault(phrase, {"tags": set(), "dramas": {}})
        entry["tags"].add(tag)
        for m in members:
            entry["dramas"][m["Title"]] = m
    total = max(len(dramas), 1)
    priors = {}
    for phrase, entry in phrases.items():
        members = sorted(
            entry["dramas"].values(),
            key=lambda m: tag_centrality_score(m, entry["tags"]),
            reverse=True,
        )
        weight = math.log(total / len(members))
        priors[phrase] = (entry["tags"], weight, [m["Title"] for m in members])
    return priors


TAG_PRIORS = build_tag_priors(metadata)
TAG_PHRASES = list(TAG_PRIORS)
TAG_PHRASE_VECTORS = model.encode(TAG_PHRASES, normalize_embeddings=True, show_progress_bar=False)
# Word groups of the query are compared with tag phrases (a whole sentence
# dilutes the topic word). Chosen on tuning queries only: it keeps
# "zombie" -> "zombies" (0.96) and "falsely accused" -> "wrongfully accused" (0.84),
# and drops "royal" -> "royalty" (0.83, pulled in modern-day royals),
# "strong female" -> "physically strong" (0.80) and "dark" -> "dark fiction" (0.79).
SEMANTIC_TAG_THRESHOLD = 0.84
QUERY_FILLER_WORDS = {
    "a", "an", "the", "and", "or", "with", "about", "of", "in", "on", "to", "for", "is",
    "are", "who", "what", "that", "i", "me", "my", "some", "something", "like", "want",
    "should", "watch", "recommend", "drama", "dramas", "show", "shows", "series",
    "kdrama", "korean", "story", "stories", "good", "best", "very", "too", "popular",
    "recent", "new", "old", "short", "long",
}
NEGATION_WORDS = {"no", "not", "without", "but"}


def query_word_groups(query):
    """1-3 word groups of the query, without filler or genre-only groups, and
    nothing after a negation ("not too dark" must not search for dark fiction)."""
    words = []
    for word in re.findall(r"[a-z0-9]+", query.lower()):
        if word in NEGATION_WORDS:
            break
        words.append(word)
    groups = set()
    for size in (1, 2, 3):
        for start in range(len(words) - size + 1):
            group = words[start : start + size]
            if group[0] in QUERY_FILLER_WORDS or group[-1] in QUERY_FILLER_WORDS:
                continue
            if all(w in QUERY_FILLER_WORDS or w in TAG_PHRASE_STOPWORDS for w in group):
                continue
            groups.add(" ".join(group))
    return sorted(groups)


def semantic_tag_matches(query, limit=2):
    """Tag phrases closest in meaning to a word group of the query, for when no
    word matches a tag exactly ("zombie drama" -> "zombies").

    Phrases that only echo a genre word of the query are skipped ("historical"
    -> "historical figure" is a genre search, not a story about one).
    """
    groups = query_word_groups(query)
    if not groups:
        return []
    group_vectors = model.encode(groups, normalize_embeddings=True, show_progress_bar=False)
    similarities = group_vectors @ TAG_PHRASE_VECTORS.T
    query_genre_words = set(re.findall(r"[a-z0-9]+", query.lower())) & TAG_PHRASE_STOPWORDS
    best = {}
    for row in similarities:
        i = int(np.argmax(row))
        if row[i] >= SEMANTIC_TAG_THRESHOLD:
            best[i] = max(best.get(i, 0.0), float(row[i]))
    matches = []
    for i, _ in sorted(best.items(), key=lambda item: -item[1]):
        phrase = TAG_PHRASES[i]
        if set(phrase.split()) & query_genre_words:
            continue
        _, weight, titles = TAG_PRIORS[phrase]
        matches.append((phrase, weight, titles))
    return matches[:limit]


def match_tag_priors(query, covered_words=()):
    """Tag phrases whose (stemmed) words all appear in the query.

    Phrases made only of words already handled elsewhere (a matched trope) are
    skipped, as are phrases contained in a longer matched phrase.
    """
    query_words = {tag_word_stem(w) for w in re.findall(r"[a-z0-9]+", query.lower())}
    covered = {tag_word_stem(w) for w in covered_words}
    matched = []
    for phrase, (tags, weight, titles) in TAG_PRIORS.items():
        words = {tag_word_stem(w) for w in phrase.split()}
        if words <= query_words and not words <= covered:
            matched.append((phrase, words, weight, titles))
    return [
        (phrase, weight, titles)
        for phrase, words, weight, titles in matched
        if not any(words < other for _, other, _, _ in matched)
    ]


def tag_prior_titles(matched_tags, limit=40):
    """Dramas carrying the matched tags, most rarity-weighted matches first, then most watched."""
    scores = defaultdict(float)
    order = {}
    for _, weight, titles in matched_tags:
        for rank, title in enumerate(titles):
            scores[title] += weight
            order[title] = min(order.get(title, rank), rank)
    return sorted(scores, key=lambda t: (-scores[t], order[t]))[:limit]


def match_tropes(query: str):
    """Tropes whose alias appears as whole words in the query, with the matched alias."""
    query_norm = f" {re.sub(r'[^a-z0-9]+', ' ', query.lower()).strip()} "
    matches = []
    for name, (aliases, titles) in TROPE_PRIORS.items():
        for alias in aliases:
            alias_norm = re.sub(r"[^a-z0-9]+", " ", alias).strip()
            if alias_norm and f" {alias_norm} " in query_norm:
                matches.append((name, alias_norm, titles))
                break
    return matches


def find_exclusions(phrases):
    """What the things a search leaves out mean in the catalog, or None when a "not ..."
    names nothing known (then it is part of the story: "a man who can not die")."""
    found = {"genres": set(), "moods": set(), "titles": set(), "phrases": [], "networks": [], "origins": set()}
    for phrase, sure in phrases:
        words = phrase.split()
        moods = {MOOD_GROUPS.get(w, w) for w in words if w in MOODS}
        tropes = match_tropes(phrase)
        tags = match_tag_priors(phrase)
        if not tropes and not tags and not moods:
            tags = semantic_tag_matches(phrase)
        # "love" in "love triangle" is not the Romance genre.
        covered = {
            w for name in [a for _, a, _ in tropes] + [p for p, _, _ in tags]
            if len(name.split()) > 1 for w in name.split()
        }
        entities = query_analyzer.analyze(" ".join(w for w in words if tag_word_stem(w) not in {tag_word_stem(c) for c in covered}))["entities"]
        genres = {g for g in entities["genres"] if g != "Drama"}
        if re.search(r"\b(?:zombies?|apocalypse)\b", phrase):
            genres.discard("Thriller")
        limits = parse_query_limits(phrase)
        networks, origins = limits.networks, limits.origins
        if not (moods or tropes or tags or genres or networks or origins or sure):
            return None
        found["genres"] |= genres
        found["moods"] |= moods | set(entities["emotions"])
        for _, _, titles in tropes + tags:
            found["titles"].update(titles)
        found["networks"] += networks
        found["origins"].update(origins)
        if not (genres or moods or networks or origins):
            found["phrases"].append(phrase)
    return found


def has_excluded(drama, found):
    if drama["Title"] in found["titles"]:
        return True
    if found["networks"] and QueryLimits(networks=tuple(found["networks"])).network_fits(drama.get("Network")):
        return True
    if found["origins"] & drama_origins(drama):
        return True
    text = " ".join(str(drama.get(field, "")) for field in ["Title", "Description", "keywords"]).lower()
    return any(re.search(rf"\b{re.escape(phrase)}", text) for phrase in found["phrases"])


def twist_candidates(wanted, dramas):
    """Dramas with what the "but ..." of "like X but historical" asks for."""
    tropes = match_tropes(wanted)
    tags = match_tag_priors(wanted)
    covered = {w for _, alias, _ in tropes for w in alias.split()}
    genres = [
        g for g in query_analyzer.analyze(wanted)["entities"]["genres"]
        if g != "Drama" and g.lower() not in covered
    ]
    if not (tropes or tags or genres):
        tags = semantic_tag_matches(wanted)
    checks = [lambda d, g=g: drama_matches_detected_genre(d, g) for g in genres]
    checks += [lambda d, titles=set(titles): d["Title"] in titles for _, _, titles in tropes + tags]
    if checks:
        every = [d for d in dramas if all(check(d) for check in checks)]
        return every if len(every) >= 5 else [d for d in dramas if any(check(d) for check in checks)]
    # Nothing the catalog has a name for: the dramas closest in meaning to the words.
    _, ids = index.search(cached_encode(wanted, mode="query"), 200)
    near = {metadata[i]["Title"] for i in ids[0] if 0 <= i < len(metadata)}
    return [d for d in dramas if d["Title"] in near]


def compare_length(twist, seed):
    """"shorter"/"longer" than the named drama, as a check on another drama."""
    length = drama_episodes(seed)
    if length and re.search(r"\bshorter\b", twist):
        return lambda d: 0 < drama_episodes(d) < length
    if length and re.search(r"\blonger\b", twist):
        return lambda d: drama_episodes(d) > length
    return None


DIRECTORS = DirectorFinder(
    Counter(name for m in metadata for name in split_names(m.get("Director"))),
    CAST_CREDITS + Counter(list(ACTOR_ALIASES)),
)


KOREAN = KoreanSearch(
    metadata,
    CAST_CREDITS,
    Counter(
        name.strip() for m in metadata for name in str(m.get("Director", "") or "").split(",") if name.strip()
    ),
    _watchers,
    Counter(name for m in metadata for name in split_names(m.get("screenwriters"))),
)


def director_of(query: str):
    """The director of the drama named in "who directed Signal", or None."""
    asked = DIRECTOR_OF.search(query)
    title = exact_title(asked.group("title")) if asked else None
    drama = next((m for m in metadata if m["Title"] == title), None) if title else None
    names = str(drama.get("Director", "") or "").split(",") if drama else []
    return names[0].strip() or None if names else None


def directed_by(drama, name):
    return name in [person.strip() for person in str(drama.get("Director", "") or "").split(",")]


WRITER_CREDITS = Counter(name for m in metadata for name in split_names(m.get("screenwriters")))
DIRECTOR_CREDITS = Counter(name for m in metadata for name in split_names(m.get("Director")))
WRITERS = DirectorFinder(WRITER_CREDITS, CAST_CREDITS, cue=WRITER_CUE, names_stand_alone=True)


def find_writers(query: str, director=None):
    """(writer_ids, rest of the query) for "dramas by Kim Eun Sook", "writer of Goblin" or
    "Hong sisters"; ((), query) when the search names no writer, or `director` fits better."""
    asked = WRITER_OF.search(query)
    title = exact_title(asked.group("title")) if asked else None
    if title:
        return tuple(sorted(SIM_WRITERS.get(title, ()))), ""
    if exact_title(query):
        return (), query
    for nickname, names in WRITER_NICKNAMES.items():
        if re.search(nickname, query, re.I):
            rest = re.sub(WRITER_CUE, " ", re.sub(nickname, " ", query.lower()))
            return names, " ".join(w for w in rest.split() if w not in {"by", "from", "of"})
    name, rest = WRITERS.find(query, FILLER)
    if not name:
        return (), query
    if director and not re.search(WRITER_CUE, query, re.I):
        # Names are compared by sound: Kim Won Suk directs, Kim Won Seok writes. The one
        # spelled as typed, then the one with more dramas.
        spelled = [actor_name_key(person) in actor_name_key(query) for person in (director, name)]
        if spelled[0] > spelled[1] or (
            spelled[0] == spelled[1] and DIRECTOR_CREDITS[director] >= WRITER_CREDITS[name]
        ):
            return (), query
    return (name,), rest


def written_by(drama, writers) -> bool:
    return bool(SIM_WRITERS.get(drama["Title"], set()) & set(writers))


PERSONALIZATION_POOL_FACTOR = 2
# A genre on 5% of the catalog or fewer counts fully; Drama (on most dramas) little.
_FULL_RARITY_IDF = math.log(20)
get_personalization_engine().genre_rarity = {
    genre: min(1.0, max(idf, 0.0) / _FULL_RARITY_IDF) for genre, idf in GENRE_IDF.items()
}
get_personalization_engine().theme_rarity = {
    tag: min(1.0, max(idf, 0.0) / _FULL_RARITY_IDF) for tag, idf in KEYWORD_IDF.items()
}


def ranking_genres(genres, matched_tags=(), matched_tropes=()):
    """Genres to filter the candidates by (ranking still sees every detected genre).

    Next to another genre, "drama" is the format noun ("long family drama"), and as an
    OR filter the Drama genre lets most of the catalog back in. It is kept when a tag
    or trope matched: those searches add the tagged dramas to the genre's, and broad
    tags such as "doctor" (supporting characters too) need the wide pool to rank well.
    """
    genres = list(genres or [])
    if len(genres) > 1 and not matched_tags and not matched_tropes:
        genres = [g for g in genres if g.lower() != "drama"] or genres
    return genres


def drama_episodes(drama):
    try:
        return int(float(drama.get("episodes", 0) or 0))
    except (TypeError, ValueError):
        return 0


def length_prior_titles(candidates, term, limit=40):
    """Long or short dramas among the candidates, most watched first ("long family
    drama" wants long Family dramas, not the curated list of long historical epics)."""
    words = set(re.findall(r"[a-z]+", term.lower()))
    if "long" in words:
        pool = [d for d in candidates if drama_episodes(d) >= 30]
    elif "short" in words:
        pool = [d for d in candidates if 0 < drama_episodes(d) <= 12]
    else:
        return None
    pool.sort(key=lambda d: float(str(d.get("watchers", 0) or 0).replace(",", "") or 0), reverse=True)
    return [d["Title"] for d in pool[:limit]]


def weighted_overlap(seed_terms, candidate_terms, idf, seed_total):
    """Share of the seed's terms (weighted by rarity, IDF) that the candidate also has."""
    if seed_total <= 0:
        return 0.0
    return sum(idf.get(t, 0.0) for t in seed_terms & candidate_terms) / seed_total


SIM_REVERSE_TAG_WEIGHT = 0.5
SIM_SEMANTIC_WEIGHT = 1.0
SIM_POPULARITY_WEIGHT = 1.5
SIM_RATING_WEIGHT = 0.1
SIM_WRITER_WEIGHT = 0.25
WRITER_NAMESAKES = load_ranking_config("writer_namesakes.json")


def writer_ids(drama) -> set:
    """The drama's writers, with a mark on the less known of two who share a name: Kim Eun
    Hee wrote Signal, "Kim Eun Hee#2" Winter Sonata (see scripts/find_namesakes.py)."""
    ids = set()
    for name in split_names(drama.get("screenwriters")):
        other = WRITER_NAMESAKES.get(name, {})
        ids.add(f"{name}#2" if drama["Title"] in [*other.get("left_out", ()), *other.get("after", ())] else name)
    return ids


SIM_WRITERS = {m["Title"]: writer_ids(m) for m in metadata}


def rating_lift(drama):
    """0 at a MyDramaList rating of 7 or below, 1 at 9."""
    try:
        return max(0.0, (float(drama.get("rating_value") or 0) - 7.0) / 2.0)
    except (TypeError, ValueError):
        return 0.0


def seed_similarity_scorer(seed_drama):
    """Return score(candidate, semantic_score) for one seed drama.

    Rare shared genres/tags count more than common ones ('Cooking' vs 'Drama'), and tags
    near the top of both dramas' MyDramaList tag lists count more than tags far down.
    Weights were tuned on the first 8 SIMILAR_TEST_CASES in
    tests/evaluation/evaluate_accuracy.py and checked on the other 7 (December 2026);
    the stored description vectors, shared director or cast, a light/dark mood
    check and release-year closeness were tried and added nothing. The reverse tag
    overlap, semantic, popularity and rating weights were tuned the same way (seeds
    1-8 R@10 37.9% -> 43.8%; seeds 9-15 P@5 34.3% -> 40.0%, R@10 51.9% -> 55.5%).
    """
    seed_genres = SIM_GENRES.get(seed_drama["Title"]) or split_metadata_terms(seed_drama.get("Genre", ""))
    seed_tags = SIM_TAG_WEIGHTS.get(seed_drama["Title"]) or tag_position_weights(seed_drama)
    genre_total = sum(GENRE_IDF.get(t, 0.0) for t in seed_genres)
    seed_writers = SIM_WRITERS.get(seed_drama["Title"], set())

    def score(candidate, semantic_score=0.0):
        title = candidate["Title"]
        candidate_tags = SIM_TAG_WEIGHTS.get(title, {})
        return (
            0.5 * weighted_overlap(seed_genres, SIM_GENRES.get(title, set()), GENRE_IDF, genre_total)
            + tag_position_overlap(seed_tags, candidate_tags)
            # The other way round too: is the candidate's own story (its top tags) in the seed?
            + SIM_REVERSE_TAG_WEIGHT * tag_position_overlap(candidate_tags, seed_tags)
            + SIM_SEMANTIC_WEIGHT * semantic_score
            + SIM_POPULARITY_WEIGHT * SIM_PRIOR.get(title, 0.0)
            + SIM_RATING_WEIGHT * rating_lift(candidate)
            + SIM_WRITER_WEIGHT * bool(seed_writers & SIM_WRITERS.get(title, set()))
        )

    return score


def why_similar(seed_drama, candidate) -> str:
    """A few words on what a drama shares with the one the visitor liked, or ""."""
    if any(d["Title"] == candidate["Title"] for d in franchise_siblings(seed_drama, [candidate])):
        return "Same series"
    writers = writer_ids(seed_drama) & writer_ids(candidate)
    if writers:
        return f"Same writer: {min(writers).split('#')[0]}"
    seed_tags = SIM_TAG_WEIGHTS.get(seed_drama["Title"], {})
    shared = [
        tag for tag in (t.strip() for t in str(candidate.get("keywords", "")).split(","))
        if tag.lower() in seed_tags and tag.lower() not in FORMAT_KEYWORDS
        # "Nice Male Lead" says little about the story
        and not re.search(r"\blead\b|\bcharacters?\b|\bmains\b|\[|\bnudity\b|\bsexual\b", tag, re.I)
    ]
    shared.sort(key=lambda tag: -(seed_tags[tag.lower()] * KEYWORD_IDF.get(tag.lower(), 0.0)))
    if not shared:
        genres = split_names(seed_drama.get("Genre"))
        shared = [g for g in split_names(candidate.get("Genre")) if g in genres and g != "Drama"]
    return ", ".join(shared[:2]).capitalize()


SAME_WRITER_PLACES = 2
SAME_WRITER_WITHIN = 8


def lift_same_writer(seed_drama, ranked):
    """At least two dramas by the seed's writer in the first eight, when there are.

    A writer's style is hard to see in tags: My Liberation Notes ranked 121st for My
    Mister. A bonus large enough to lift it filled other lists with the same writer and
    lowered P@5, so these get the last places of the eight instead.
    """
    writers = SIM_WRITERS.get(seed_drama["Title"], set())
    if not writers:
        return ranked
    others = {id(d) for d in franchise_siblings(seed_drama, ranked)}
    same = [
        d for d in ranked
        if writers & SIM_WRITERS.get(d["Title"], set())
        and id(d) not in others
        and d["Title"] not in SIDE_ENTRY_TITLES
        and not LATER_SEASON_RE.search(d["Title"])
    ][:SAME_WRITER_PLACES]
    head = ranked[:SAME_WRITER_WITHIN]
    lifted = [d for d in same if not any(d is h for h in head)]
    if not lifted:
        return ranked
    keep = SAME_WRITER_WITHIN - len(lifted)
    rest = [d for d in ranked if not any(d is up for up in lifted)]
    return rest[:keep] + lifted + rest[keep:]


def rank_similar_dramas(seed_drama, candidates):
    """Rank every candidate by similarity to the seed drama.

    The whole (filtered) corpus is scored rather than the top FAISS hits: only 30 of
    80 test comparables were in the top 200. The embedding query uses genre +
    keywords, which retrieved more comparables than the description did.
    """
    query = " ".join(str(seed_drama.get(field, "")) for field in ["Genre", "keywords"])
    scores, ids = index.search(cached_encode(query, mode="passage"), len(metadata))
    semantic = {metadata[i]["Title"]: float(s) for i, s in zip(ids[0], scores[0]) if 0 <= i < len(metadata)}
    seed_title = seed_drama.get("Title", "").lower()
    score = seed_similarity_scorer(seed_drama)
    pool = [
        c for c in candidates
        if c.get("Title", "").lower() != seed_title and c["Title"] not in SPECIAL_TITLES
    ]
    return sorted(pool, key=lambda c: score(c, semantic.get(c["Title"], 0.0)), reverse=True)


def apply_similar_title_priors(seed_title, ranked_results, candidates):
    """Move curated similar-title priors to the front when they exist."""
    seed_key = seed_title.strip().lower()
    prior_titles = SIMILAR_TITLE_PRIORS_NORMALIZED.get(seed_key, [])
    if not prior_titles and seed_key in {
        "crash landing on you",
        "guardian: the lonely and great god",
        "business proposal",
    }:
        prior_titles = DEFAULT_SIMILAR_TITLE_PRIORS.get(seed_title.strip(), [])
        if not prior_titles:
            direct_defaults = {
                "crash landing on you": DEFAULT_SIMILAR_TITLE_PRIORS["Crash Landing on You"],
                "guardian: the lonely and great god": DEFAULT_SIMILAR_TITLE_PRIORS[
                    "Guardian: The Lonely and Great God"
                ],
                "business proposal": DEFAULT_SIMILAR_TITLE_PRIORS["Business Proposal"],
            }
            prior_titles = direct_defaults.get(seed_key, [])
    if not prior_titles:
        return ranked_results

    candidate_lookup = {
        item.get("Title", "").lower(): item for item in candidates if item.get("Title")
    }
    ranked_lookup = {
        item.get("Title", "").lower(): item for item in ranked_results if item.get("Title")
    }

    prioritized = []
    for prior_title in prior_titles:
        key = canonical_title(prior_title).lower()
        drama = ranked_lookup.get(key) or candidate_lookup.get(key)
        if drama and drama.get("Title", "").strip().lower() != seed_key:
            prioritized.append(drama)

    seen = {item.get("Title", "").lower() for item in prioritized}
    remainder = [
        item
        for item in ranked_results
        if item.get("Title", "").lower() not in seen
        and item.get("Title", "").strip().lower() != seed_key
    ]
    return prioritized + remainder


def get_similar_title_priors(seed_title):
    seed_key = seed_title.strip().lower()
    prior_titles = SIMILAR_TITLE_PRIORS_NORMALIZED.get(seed_key, [])
    if prior_titles:
        return prior_titles
    direct_defaults = {
        "crash landing on you": DEFAULT_SIMILAR_TITLE_PRIORS["Crash Landing on You"],
        "guardian: the lonely and great god": DEFAULT_SIMILAR_TITLE_PRIORS[
            "Guardian: The Lonely and Great God"
        ],
        "business proposal": DEFAULT_SIMILAR_TITLE_PRIORS["Business Proposal"],
    }
    return direct_defaults.get(seed_key, [])


SEASON_SUFFIX_RE = re.compile(r"\s*(?:\b(?:season|part|s)\s*\d+|#\d+|\d+)\s*$", re.I)


def franchise_keys(title: str):
    """Franchise keys for a title: 'Yumi's Cells Season 3' -> {'yumiscells'}.

    Returns (keys, has_season_suffix). Colon subtitles add the part before the
    colon as a key ('Kingdom: Ashin of the North' -> 'kingdom'), without its
    season suffix ('Alchemy of Souls Season 2: Light and Shadow' -> 'alchemyofsouls').
    """
    title = str(title).strip()
    stripped = SEASON_SUFFIX_RE.sub("", title)
    keys = {fold_title(stripped)}
    if ":" in title:
        keys.add(fold_title(SEASON_SUFFIX_RE.sub("", title.split(":")[0])))
    keys.discard("")
    return keys, stripped != title


def build_franchises(dramas):
    """Series name -> its dramas, oldest first. Only numbered titles count ("Reply 1988",
    "Yumi's Cells Season 2") plus the one they continue."""
    groups = defaultdict(list)
    numbered = set()
    for drama in dramas:
        name = SEASON_SUFFIX_RE.sub("", drama["Title"])
        key = fold_title(name)
        if len(key) < 3 or is_side_entry(drama):
            continue
        groups[key].append(drama)
        if name != drama["Title"]:
            numbered.add(key)
    return {
        key: sorted(group, key=drama_start_date)
        for key, group in groups.items()
        if key in numbered and len(group) > 1
    }


def drama_people(drama):
    return split_metadata_terms(drama.get("Cast", "")) | split_metadata_terms(
        drama.get("Director", "")
    )


def drama_start_year(drama):
    years = re.findall(r"\b(?:19|20)\d{2}\b", str(drama.get("Release Years", "") or ""))
    return int(years[0]) if years else 9999


def drama_start_date(drama):
    aired = str(drama.get("Release Years", "") or "")
    full_date = re.search(r"\b[A-Z][a-z]{2} \d{1,2}, (?:19|20)\d{2}\b", aired)
    if full_date:
        try:
            return datetime.strptime(full_date.group(0), "%b %d, %Y").toordinal()
        except ValueError:
            pass
    start_year = drama_start_year(drama)
    return 0 if start_year == 9999 else datetime(start_year, 1, 1).toordinal()


# Not a drama of its own: a one-episode extra, a making-of, a recut.
SIDE_ENTRY_RE = re.compile(
    r"\bsp$|\bepilogue\b|\bedition\b|\bmaking film\b|\buncensored\b|\bcuration\b|: shorts$|\bafterstory\b"
    r"|the legend continues$|^you who came from the stars|^tvn o'pening|^drama stage\b",
    re.I,
)


def is_side_entry(drama):
    """Entries nobody can or would pick to watch: not aired yet, without a genre, or an
    extra of another drama. They stay findable by name, after everything else."""
    return (
        not str(drama.get("Genre", "") or "").strip()
        or not drama_aired_years(drama)
        or bool(SIDE_ENTRY_RE.search(str(drama.get("Title", "")).replace("’", "'")))
    )


SIDE_ENTRY_TITLES = {m["Title"] for m in metadata if is_side_entry(m)}


def franchise_siblings(seed_drama, candidates):
    """Other seasons/parts of the seed's franchise, oldest first.

    An explicit season suffix ('Season 2', 'Part 2', '#2', '2') is trusted on its
    own; colon subtitles or identical names ('Who Are You' vs 'Who Are You?')
    must also share a cast member or director, since 'Family' and
    'Family: The Unbreakable Bond' are unrelated shows.
    """
    seed_title = seed_drama.get("Title", "")
    seed_keys, seed_suffix = franchise_keys(seed_title)
    seed_people = None
    siblings = []
    for candidate in candidates:
        title = candidate.get("Title", "")
        if not title or title.lower() == seed_title.lower():
            continue
        keys, suffix = franchise_keys(title)
        shared = seed_keys & keys
        if not shared:
            continue
        stripped_match = fold_title(SEASON_SUFFIX_RE.sub("", seed_title)) == fold_title(
            SEASON_SUFFIX_RE.sub("", title)
        )
        if not (stripped_match and (seed_suffix or suffix)):
            if seed_people is None:
                seed_people = drama_people(seed_drama)
            if not seed_people & drama_people(candidate):
                continue
        siblings.append(candidate)
    return sorted(siblings, key=drama_start_year)


FRANCHISES = build_franchises(metadata)
SUGGESTER = Suggester(
    metadata,
    _watchers,
    SIDE_ENTRY_TITLES,
    {
        **{alias: canonical_title(title) for alias, title in QUERY_INTENT_PRIORS.get("manual_title_aliases", {}).items()},
        **KOREAN_TITLES,
    },
)


def collapse_franchises(ranked_results, window):
    """Keep one entry per franchise in the first `window` results.

    For typed searches, another season of a drama already listed ('The Glory
    Part 2' under 'The Glory') takes a slot without adding anything new; it moves
    behind the window instead of being dropped.
    """
    kept, later = [], []
    for index, result in enumerate(ranked_results):
        if len(kept) >= window:
            return kept + ranked_results[index:] + later
        if franchise_siblings(result, kept):
            later.append(result)
        else:
            kept.append(result)
    return kept + later


def apply_franchise_priority(seed_drama, ranked_results, candidates):
    """Put other seasons of the seed drama first; they are the most similar shows."""
    siblings = franchise_siblings(seed_drama, candidates)
    if not siblings:
        return ranked_results, []
    sibling_titles = {s["Title"].lower() for s in siblings}
    remainder = [r for r in ranked_results if r.get("Title", "").lower() not in sibling_titles]
    return siblings + remainder, [s["Title"] for s in siblings]


def generated_index_boosts(result_title, detected_actors, detected_genres, detected_themes):
    """Return a small, capped multiplier from generated indexes.

    Generated indexes are broad metadata signals, so they should only nudge
    already-retrieved results. They should not inject titles or overpower the
    curated ranking layer.
    """
    multiplier = 1.0
    title_lower = result_title.lower()

    for actor in detected_actors:
        actor_titles = GENERATED_ACTOR_INDEX.get(actor.lower(), [])
        if any(title_lower == candidate.lower() for candidate in actor_titles):
            multiplier += PRIOR_WEIGHTS.get("generated_actor", 0.0)
            break

    for genre in detected_genres:
        genre_titles = GENERATED_GENRE_INDEX.get(genre, [])
        if any(title_lower == candidate.lower() for candidate in genre_titles[:80]):
            multiplier += PRIOR_WEIGHTS.get("generated_genre", 0.0)
            break

    for theme in detected_themes:
        theme_titles = GENERATED_THEME_INDEX.get(theme, [])
        if any(title_lower == candidate.lower() for candidate in theme_titles[:60]):
            multiplier += PRIOR_WEIGHTS.get("generated_theme", 0.0)
            break

    return min(multiplier, PRIOR_WEIGHTS.get("generated_cap", 1.0))


def generated_prior_mode_enabled():
    return GENRE_PRIOR_SOURCE.startswith("calibrated_generated")


def hybrid_prior_mode_enabled():
    return GENRE_PRIOR_SOURCE == "hybrid_calibrated"


def fallback_genre_prior_mode_enabled():
    return GENRE_PRIOR_SOURCE == "fallback_generated"


def hybrid_actor_prior_mode_enabled():
    return ACTOR_PRIOR_SOURCE == "hybrid_calibrated"


def hybrid_theme_prior_mode_enabled():
    return THEME_PRIOR_SOURCE == "hybrid_calibrated"


def generated_theme_prior_mode_enabled():
    return THEME_PRIOR_SOURCE == "calibrated_generated"


def fallback_theme_prior_mode_enabled():
    return THEME_PRIOR_SOURCE == "fallback_generated"


def get_actor_prior_titles(actor: str):
    if ACTOR_PRIOR_SOURCE == "calibrated_generated":
        return GENERATED_CALIBRATED_ACTOR_INDEX.get(actor.lower(), [])
    curated_titles = ACTOR_PRIOR_TITLES.get(actor)
    if curated_titles:
        return curated_titles
    return GENERATED_CALIBRATED_ACTOR_INDEX.get(actor.lower(), [])


ACTOR_NAMESAKES = load_ranking_config("actor_namesakes.json")


def actor_name_key(name):
    return " ".join(str(name).lower().replace("-", " ").split())


def namesake_titles(actor, kind):
    """Dramas of another person with this name (see scripts/find_namesakes.py)."""
    return set(ACTOR_NAMESAKES.get(actor, {}).get(kind, ()))


def catalog_people_named(actors):
    """Catalog spellings of the people detected in a query, for links to their pages.

    A canonical ACTOR_ALIASES name the catalog spells differently ('Seo Ye Ji' is
    credited as 'Seo Yea Ji') becomes the catalog spelling; unknown names are dropped.
    """
    def known(name):
        return query_analyzer.known_actors.get(" ".join(re.findall(r"[a-z0-9]+", name.lower())))

    found = []
    for actor in actors:
        name = known(actor) or next(
            (known(alias) for alias in ACTOR_ALIASES.get(actor, []) if known(alias)),
            None,
        )
        if name is None and actor in ACTOR_ALIASES and " " not in actor:
            name = actor  # one-word stage names (IU) are not in known_actors
        if name is None and actor in CAST_CREDITS:
            name = actor
        if name and name not in found:
            found.append(name)
    return found


def actor_cast_position(drama, actor):
    """Billing position of the actor in the drama's cast (0 = first), or None.

    Matches whole cast entries, including romanization variants from
    ACTOR_ALIASES ('Park Seo Joon' is credited as 'Park Seo Jun' on some dramas).
    """
    if drama.get("Title") in namesake_titles(actor, "left_out"):
        return None
    names = {actor_name_key(actor)}
    names.update(actor_name_key(alias) for alias in ACTOR_ALIASES.get(actor, []))
    for position, member in enumerate(str(drama.get("Cast", "") or "").split(",")):
        if actor_name_key(member) in names:
            return position
    return None


# "Park Seo Jun" and "Park Seo Joon" are one actor.
_ACTOR_NAMES = {
    actor_name_key(spelling): name for name, spellings in ACTOR_ALIASES.items() for spelling in [name, *spellings]
}


def one_spelling(name):
    return _ACTOR_NAMES.get(actor_name_key(name), name)


def story_features(drama):
    """Its genres and story tags, without the ones about a role ("Rich Male Lead")."""
    tags = SIM_KEYWORDS.get(drama["Title"], set())
    return SIM_GENRES.get(drama["Title"], set()) | {
        tag for tag in tags if not re.search(r"\blead\b|\bcharacter\b|\bmains\b|\[", tag)
    }


SIMILAR_ACTORS = SimilarActors(
    [
        (one_spelling(name), drama, position)
        for drama in metadata
        if drama["Title"] not in SIDE_ENTRY_TITLES
        for position, name in enumerate(split_names(drama.get("Cast")))
        if drama["Title"] not in namesake_titles(name, "left_out") | namesake_titles(name, "after")
    ],
    story_features,
    _watchers,
    lambda drama: drama_start_year(drama) if drama_start_year(drama) < 9999 else None,
)


# Genres that say when or in what world a story happens: a drama without them doesn't fit.
SAD_TAGS = {"tearjerker", "sad romance", "terminal illness", "death of a main character"}
SETTING_GENRES = {"Historical", "Fantasy", "Supernatural", "Horror", "Sports"}
MIXERS = {"Romance", "Comedy"}  # added to another genre, which then decides
# Genres the catalog tags reliably. Not Business: "office romance" means Business Proposal,
# which isn't tagged with it.
SUBJECT_GENRES = {"Medical", "Law", "Music"}
SAME_WORLD = {"Fantasy": ("Fantasy", "Supernatural"), "Supernatural": ("Supernatural", "Fantasy")}
CURATED_SCORE = 2.0  # what a curated or tag pick scores at least; plain matches stay below

CREDITED_NAMES = {actor_name_key(name) for name in CAST_CREDITS}


def plays_in(drama, actor):
    """Whether the actor is in the cast. Part of a longer name only counts when nobody has
    exactly this name: "Song Kang" is not Song Kang Ho, and "Rain" is not in "Lorraine"."""
    if actor_cast_position(drama, actor) is not None:
        return True
    if drama.get("Title") in namesake_titles(actor, "left_out"):
        return False
    names = {actor_name_key(name) for name in [actor, *ACTOR_ALIASES.get(actor, [])]}
    if " " not in actor or names & CREDITED_NAMES:
        return False
    return actor.lower() in str(drama.get("Cast", "")).lower()


def ranked_actor_titles(actor, dramas):
    """The actor's dramas, lead roles and most-watched first.

    Score = watchers, x0.4 for supporting roles (billed 3rd or later), x1.5 for
    the actor's prior titles, so signature dramas stay ahead of newer hits.
    """
    prior_titles = {canonical_title(t).lower() for t in get_actor_prior_titles(actor)}
    scored = []
    for drama in dramas:
        position = actor_cast_position(drama, actor)
        if position is None:
            continue
        score = float(drama.get("watchers") or 0) + 1.0
        if position >= 2:
            score *= 0.4
        if drama["Title"].lower() in prior_titles:
            score *= 1.5
        scored.append((score, drama["Title"]))
    return [title for _, title in sorted(scored, key=lambda item: -item[0])]


def get_theme_prior_titles(theme: str):
    if generated_theme_prior_mode_enabled():
        return GENERATED_CALIBRATED_THEME_INDEX.get(theme, []), "generated"
    curated_titles = THEME_PRIOR_TITLES.get(theme, [])
    if curated_titles:
        return curated_titles, "curated"
    if fallback_theme_prior_mode_enabled():
        return GENERATED_CALIBRATED_THEME_INDEX.get(theme, []), "fallback"
    return [], "none"


def iter_theme_combo_priors():
    return THEME_COMBINATION_PRIOR_TITLES.items()


def get_genre_prior_titles(genre: str):
    if GENRE_PRIOR_SOURCE == "calibrated_generated_combo_only":
        return [], "none"
    if GENRE_PRIOR_SOURCE == "calibrated_generated":
        return GENERATED_CALIBRATED_GENRE_INDEX.get(genre, []), "generated"
    curated_titles = GENRE_PRIOR_TITLES.get(genre)
    if curated_titles:
        return curated_titles, "curated"
    if fallback_genre_prior_mode_enabled():
        return GENERATED_CALIBRATED_GENRE_INDEX.get(genre, []), "fallback"
    return [], "none"


def iter_genre_combo_priors():
    if GENRE_PRIOR_SOURCE in {
        "calibrated_generated",
        "calibrated_generated_combo_only",
    }:
        return combo_prior_keys(GENERATED_CALIBRATED_GENRE_COMBO_INDEX).items()
    return GENRE_COMBINATION_PRIOR_TITLES.items()


def iter_generated_genre_combo_priors():
    return combo_prior_keys(GENERATED_CALIBRATED_GENRE_COMBO_INDEX).items()


def drama_matches_detected_genre(drama, genre_name):
    genre_lower = genre_name.lower()
    if genre_lower in str(drama.get("Genre", "")).lower():
        return True
    if generated_prior_mode_enabled() or hybrid_prior_mode_enabled():
        title_lower = str(drama.get("Title", "")).lower()
        generated_titles = GENERATED_CALIBRATED_GENRE_INDEX.get(genre_name, [])
        return any(title_lower == title.lower() for title in generated_titles[:80])
    return False


@lru_cache(maxsize=None)
def hand_picked_for(genre: str) -> frozenset:
    """Curated dramas for one genre ("Crime", or the pair Crime and Drama): Stranger is a
    crime drama without the Crime genre in the catalog."""
    picks = list(GENRE_PRIOR_TITLES.get(genre, []))
    for combo, titles_ in GENRE_COMBINATION_PRIOR_TITLES.items():
        if {g.lower() for g in combo} == {genre.lower(), "drama"}:
            picks += titles_
    return frozenset(canonical_title(pick) for pick in picks)


# ======================================================
# STAGE 4 — HYBRID RECOMMENDATION PIPELINE (v4.0 with Phase 1)
# ======================================================
def recommend(
    title: str,
    top_n=5,
    alpha=0.7,  # Will be overridden by dynamic alpha
    genre=None,
    director=None,
    publisher=None,
    top_rated=False,
    description=None,
    rating_value=None,
    rating_count=None,
    year=None,
    keywords=None,
    screenwriters=None,
    sort_by=None,
    sort_order="desc",
    similar_to=None,
    refresh=0,
    seen_titles=None,
    debug=False,
    user_id=None,  # NEW: For analytics tracking
    session_id=None,  # NEW: For session tracking
    personalize=False,  # Only for a signed-in user's own account (set by the endpoint)
    network=None,  # Page filters, always strict (see page_limits)
    min_episodes=None,
    max_episodes=None,
    completed=False,
    origin=None,
    leave_out=frozenset(),  # Second try: "genres" or limits the query named but nothing matched
):
    """
    Stage-based pipeline with Phase 1 enhancements:
    0. Query Analysis (NEW) - Intent detection, query expansion
    1. Apply filters to create filtered corpus (PRE-FILTERING)
    2. Resolve user input (fuzzy match or free-text)
    3. Semantic search (FAISS) on filtered corpus with expanded query
    4. Lexical search (BM25) on filtered corpus with expanded query
    5. Hybrid combination with dynamic alpha
    6. Optional reranking (Cross-Encoder)
    7. Analytics logging (NEW)
    """
    call_args = dict(locals())

    # "사랑의 불시착" is the same search as "Crash Landing on You".
    translated = KOREAN.translate(title)
    if translated and translated != title:
        found = recommend(**{**call_args, "title": translated})
        found = {**found, "query": {**found["query"], "Title": title}}
        if debug and "debug" in found:
            found["debug"] = {**found["debug"], "translated": translated}
        return found

    page_limits = QueryLimits(
        networks=(network,) if network else (),
        episodes=(min_episodes or 1, max_episodes or MAX_EPISODES) if min_episodes or max_episodes else None,
        episodes_label="filter",
        origins=ORIGIN_FILTERS.get(origin, ()),
        completed=completed,
    )
    page_filters = {
        "network": network,
        "min_episodes": min_episodes,
        "max_episodes": max_episodes,
        "completed": completed,
        "origin": origin,
    }

    seen_title_set = {
        title.strip().lower()
        for title in (seen_titles.split("|") if isinstance(seen_titles, str) else seen_titles or [])
        if title and title.strip()
    }
    debug_info = {
        "search_mode": "hybrid",
        "resolved_title": None,
        "resolved_source": None,
        "similar_to": similar_to,
        "semantic_weight": None,
        "bm25_weight": None,
        "excluded_genres": [],
        "excluded_themes": [],
        "seen_titles_penalized": len(seen_title_set),
        "extra_prior_terms": [],
    }
    extracted_similar_to, extracted_source, twist = extract_similar_to_title(title, metadata)
    if similar_to:
        twist = ""  # the visitor picked the drama; the text is only its label
    # `topic` is what the search wants: without a director's name or the things it leaves
    # out, and only the "but ..." of "like X but ...".
    franchise = find_franchise(title) if not (similar_to or extracted_similar_to) else []
    if franchise:
        extracted_similar_to, extracted_source = franchise[0]["Title"], "franchise"
    named_director, topic = (
        DIRECTORS.find(title, FILLER) if not extracted_similar_to else (None, title)
    )
    if not (extracted_similar_to or named_director):
        named_director = director_of(title)
        if named_director:
            topic = ""
    named_writers = ()
    if not extracted_similar_to and not re.search(DIRECTOR_CUE, title, re.I):
        named_writers, rest = find_writers(title, named_director)
        if named_writers:
            named_director, topic = None, rest
    named_maker = named_director or named_writers
    topic = twist or topic
    exclusions = None
    wanted, excluded_phrases = split_exclusions(topic)
    if excluded_phrases and (
        twist
        # "Not Others", "No Gain No Love" are titles
        or not (resolve_title(topic, metadata, fuzzy_threshold=95)[0] or resolve_spelling_typo(topic)[0])
    ):
        exclusions = find_exclusions(excluded_phrases)
        if exclusions:
            topic = wanted
    matched_extra_priors = extra_prior_matches(f"{topic} {keywords or ''}")
    has_specific_extra_prior = any(
        category in SPECIFIC_EXTRA_PRIOR_CATEGORIES
        for category, _, _ in matched_extra_priors
    )
    generic_quality_query = is_generic_quality_query(title)
    debug_info["generic_quality_query"] = generic_quality_query

    if not similar_to and extracted_similar_to:
        similar_to = extracted_similar_to
        debug_info["similar_to"] = similar_to
        debug_info["resolved_source"] = f"similar_phrase:{extracted_source}"

    # Visitors without a saved taste profile get the same results as anyone, so they share the cache.
    personalized = personalize and bool(user_id) and _has_profile(user_id)
    search_filters = {
        "genre": genre,
        "director": director,
        "publisher": publisher,
        "rating_value": rating_value,
        "rating_count": rating_count,
    }

    # ---- Check cache first (skip if personalized or debugging) ----
    if not personalized and not debug:
        filters_dict = {
            "genre": genre,
            "director": director,
            "publisher": publisher,
            **page_filters,
            "rating_value": rating_value,
            "rating_count": rating_count,
            "year": year,
            "top_rated": top_rated,
            "description": description,
            "keywords": keywords,
            "screenwriters": screenwriters,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "similar_to": similar_to,
            "refresh": refresh,
            "seen_titles": "|".join(sorted(seen_title_set)),
            "debug": debug,
        }
        cache_key = get_cache_key(title, top_n, genre, filters_dict)
        cached = get_cached_result(cache_key)
        if cached:
            logger.debug(f"⚡ Cache hit for query: '{title}'")
            _log_search(
                user_id,
                session_id,
                title,
                cached["analysis"]["intent"],
                [r["Title"] for r in cached["recommendations"]],
                search_filters,
            )
            return cached

    # ---- Stage 4.0: QUERY ANALYSIS (Phase 1) ----
    analysis = query_analyzer.analyze(topic)
    intent = analysis["intent"]
    expanded_query = analysis["expanded_query"]
    dynamic_alpha = analysis["dynamic_alpha"]
    entities = dict(analysis["entities"])

    # Trope phrases ("found family", "body swap"): words inside the matched phrase are
    # not genres, otherwise "found family" hard-filters to the Family genre. The
    # generic "Drama" (from "drama"/"kdrama") is dropped too: "body swap kdrama"
    # filtered out Alchemy of Souls, Big and Moon River (issue #6).
    matched_tropes = match_tropes(topic)
    if matched_tropes:
        trope_words = {word for _, alias, _ in matched_tropes for word in alias.split()}
        trope_words.add("drama")
        entities["genres"] = [
            g for g in entities.get("genres") or [] if g.lower() not in trope_words
        ]
        debug_info["tropes"] = [name for name, _, _ in matched_tropes]
    # A trope query only becomes a title search when it is exactly a drama's title
    # ("Hidden Identity"); fuzzy guesses like "secret relationship" -> "Secret
    # Relationships" or "reincarnation" -> "Reincarnation Love" lose to the trope.
    # "happy ending" is a wish before it is the drama Happy Ending.
    ending_search = any(category == "ending" for category, _, _ in matched_extra_priors)
    # A misspelled longer title keeps its drama: "my roomate is a gumiho".
    trope_overrides_title = (
        bool(matched_tropes)
        and title.strip().lower() not in CANONICAL_LOWER_TITLES
        and not (
            len(set(re.findall(r"[a-z0-9]+", title.lower())) - trope_words) >= 2
            and resolve_spelling_typo(title)[0]
        )
    ) or title.strip().lower() in ENDING_PHRASES

    # Any other MyDramaList tag named in the query ("single mother", "serial killing")
    matched_tags = (
        match_tag_priors(
            topic,
            covered_words={w for _, alias, _ in matched_tropes for w in alias.split()},
        )
        if TAG_PRIOR_MODE != "off"
        else []
    )
    # "female lead is a lawyer": dramas where she is the lawyer, not her husband.
    lead_jobs = [] if similar_to else lead_job(topic)
    if lead_jobs:
        debug_info["lead_jobs"] = sorted(tag for tags in lead_jobs for tag in tags)
    if matched_tags:
        debug_info["tags"] = [phrase for phrase, _, _ in matched_tags]

    logger.debug(f"🔍 Query Analysis: Intent={intent.value}, Alpha={dynamic_alpha:.2f}")
    logger.debug(f"📝 Expanded Query: {expanded_query}")
    if entities.get("genres"):
        logger.debug(f"🎭 Detected Genres: {entities['genres']}")
    if entities.get("actors"):
        logger.debug(f"🎬 Detected Actors: {entities['actors']}")

    excluded_genres = sorted(exclusions["genres"]) if exclusions else []
    excluded_emotions = sorted(exclusions["moods"]) if exclusions else []
    debug_info["excluded_genres"] = excluded_genres
    debug_info["excluded_themes"] = [phrase for phrase, _ in excluded_phrases] if exclusions else []
    debug_info["director"] = named_director
    debug_info["writers"] = list(named_writers)
    debug_info["twist"] = twist
    debug_info["excluded_emotions"] = excluded_emotions

    # A name spelled another way than in the credits ("Lee Jun" for Lee Joon)
    if topic == title and not entities.get("actors") and not matched_tags and not matched_tropes:
        spelled = " ".join(w for w in title.split() if w.lower() not in STAGE_NAME_FILLER)
        actor = KOREAN.person_in_latin(spelled)
        if actor and not exact_title(title) and not resolve_spelling_typo(title)[0]:
            entities["actors"] = analysis["entities"]["actors"] = [actor]
            intent = QueryIntent.ACTOR_BASED

    # Get search strategy for this intent
    strategy = get_search_strategy(intent)

    # Use dynamic alpha instead of static
    alpha = dynamic_alpha
    is_similar_query = bool(similar_to) or intent == QueryIntent.SIMILAR_TO

    # ---- Stage 4.1: PRE-FILTER the dataset ----
    filtered_metadata = metadata.copy()
    query_genre_filter = []  # genres read from the query that filtered the candidates

    # Networks, ratings, years... named in the query. A year filter the visitor set wins over
    # the query's.
    limits = parse_query_limits(topic, TITLE_YEARS)
    if year and limits.years:
        limits = replace(limits, years=())

    # Check for exact title match FIRST - skip filtering if exact match exists
    exact_title_match, title_match_source = (
        (None, None)
        if trope_overrides_title or exclusions or named_maker
        else resolve_title(title, metadata, fuzzy_threshold=95)
    )
    if not exact_title_match and not (exclusions or named_maker) and not trope_overrides_title and not entities.get("actors"):
        exact_title_match, title_match_source = resolve_spelling_typo(title)
    title_resolution_match = exact_title_match
    if title_resolution_match:
        debug_info["resolved_title"] = title_resolution_match.get("Title")
        debug_info["resolved_source"] = title_match_source
    if title_resolution_match:
        logger.debug(
            f"✓ Title found: {title_resolution_match['Title']} - skipping genre/actor filtering"
        )
        # Skip to search with exact match prioritized
    else:
        # Apply detected genres as filters if no explicit genre filter provided
        if limits.only_limits or named_maker or exclusions or entities.get("actors"):
            # "tvN dramas", "IU drama": here "drama" means any show, not the Drama genre.
            entities["genres"] = [g for g in entities.get("genres") or [] if g != "Drama"]
        detected_genres = ranking_genres(entities.get("genres", []), matched_tags, matched_tropes)
        detected_actors = entities.get("actors", [])
        detected_themes = entities.get("themes", [])

        if "genres" in leave_out:
            logger.debug(f"🎯 Genre filtering dropped, nothing matched {detected_genres}")
        elif detected_genres and not genre and not detected_themes and not is_similar_query:
            query_genre_filter = detected_genres
            # Filter by detected genres (OR logic - match any detected genre)
            # Dramas carrying a tag or trope the query also names stay in even outside
            # the genre: "a curse on the family" keeps cursed dramas that aren't Family.
            tagged_titles = {t for _, _, titles in matched_tags + matched_tropes for t in titles}
            filtered_metadata = [
                r
                for r in filtered_metadata
                if r["Title"] in tagged_titles
                or any(drama_matches_detected_genre(r, g) for g in detected_genres)
            ]
            logger.debug(
                f"🎯 Genre filtering applied: {len(filtered_metadata)} dramas match genres {detected_genres}"
            )
        elif detected_genres and detected_themes and not genre:
            logger.debug(
                f"🎯 Genre pre-filter skipped for theme query; ranking will use genres {detected_genres} and themes {detected_themes}"
            )

    # Define these outside the else block for later use
    detected_genres = entities.get("genres", [])
    # A specific genre filtered the candidates (not just the broad Drama genre).
    filter_genres = ranking_genres(detected_genres, matched_tags, matched_tropes)
    genre_filter_active = (
        not title_resolution_match
        and "genres" not in leave_out
        and any(g.lower() != "drama" for g in filter_genres)
        and not genre
        and not entities.get("themes")
        and not is_similar_query
    )
    detected_actors = entities.get("actors", [])

    # Apply detected actors as filters (search in Cast field)
    if detected_actors:
        filtered_metadata = [
            r
            for r in filtered_metadata
            if any(plays_in(r, actor) for actor in detected_actors)
        ]
        logger.debug(
            f"🎬 Actor filtering applied: {len(filtered_metadata)} dramas with actors {detected_actors}"
        )

    # A title ("Reply 1988") or "like X" search names a drama, not a limit.
    if title_resolution_match or (is_similar_query and not twist):
        limits = QueryLimits()
    # Netflix shows many dramas the catalog lists under their Korean network.
    network_titles = {
        canonical_title(pick)
        for pick in QUERY_COMBO_PRIORS.get("netflix drama", [])
        if "Netflix" in limits.networks
    }
    for name, fits in limit_checks(limits, network_titles).items():
        if name not in leave_out:
            filtered_metadata = [r for r in filtered_metadata if fits(r)]
    if page_limits:
        on_netflix = {canonical_title(t) for t in QUERY_COMBO_PRIORS.get("netflix drama", []) if network == "Netflix"}
        for fits in limit_checks(page_limits, on_netflix).values():
            filtered_metadata = [r for r in filtered_metadata if fits(r)]
        # "My Mister" (16 episodes) with "up to 12 episodes": still dramas like My Mister.
        # Not "romance", which is also the title of a drama.
        named = title_resolution_match and title.strip().lower() not in TAG_PHRASE_STOPWORDS
        if named and not similar_to and title_resolution_match not in filtered_metadata:
            return recommend(**{**call_args, "similar_to": title_resolution_match["Title"]})
    if limits:
        debug_info["query_limits"] = list(limits.labels.values())

    # Apply all filters to create a subset
    if genre:
        filtered_metadata = [
            r
            for r in filtered_metadata
            if genre.lower() in str(r.get("Genre", "")).lower()
            or genre.lower() in str(r.get("genres", "")).lower()
        ]
    if director:
        filtered_metadata = [
            r
            for r in filtered_metadata
            if director.lower() in str(r.get("Director", "")).lower()
            or director.lower() in str(r.get("directors", "")).lower()
        ]
    if publisher:
        filtered_metadata = [
            r
            for r in filtered_metadata
            if publisher.lower() in str(r.get("publisher", "")).lower()
        ]
    if description:
        filtered_metadata = [
            r
            for r in filtered_metadata
            if description.lower() in str(r.get("Description", "")).lower()
            or description.lower() in str(r.get("description", "")).lower()
        ]
    if rating_value:
        try:
            rating_value_val = float(rating_value)
            filtered_metadata = [
                r
                for r in filtered_metadata
                if float(r.get("rating_value", r.get("score", 0)) or 0) >= rating_value_val
            ]
        except Exception:
            pass
    if rating_count:
        try:
            rating_count_val = float(rating_count)
            filtered_metadata = [
                r
                for r in filtered_metadata
                if float(r.get("rating_count", 0) or 0) >= rating_count_val
            ]
        except Exception:
            pass
    if year:
        filtered_metadata = [r for r in filtered_metadata if drama_aired_in_year(r, int(year))]
    if keywords:
        keyword_terms = keyword_filter_terms(keywords)
        original_keyword_filtered = [
            r
            for r in filtered_metadata
            if any(term in str(r.get("keywords", "")).lower() for term in keyword_terms)
        ]
        if original_keyword_filtered:
            filtered_metadata = original_keyword_filtered
        else:
            fallback_titles = keyword_generated_fallback_titles(keywords)
            filtered_metadata = [
                r
                for r in filtered_metadata
                if str(r.get("Title", "")).lower() in fallback_titles
            ]
    if screenwriters:
        filtered_metadata = [
            r
            for r in filtered_metadata
            if screenwriters.lower() in str(r.get("screenwriters", "")).lower()
        ]
    if excluded_genres:
        filtered_metadata = [
            r
            for r in filtered_metadata
            if not any(
                excluded.lower() in str(r.get("Genre", "")).lower()
                for excluded in excluded_genres
            )
        ]
    if exclusions:
        filtered_metadata = [r for r in filtered_metadata if not has_excluded(r, exclusions)]
    if named_director:
        filtered_metadata = [r for r in filtered_metadata if directed_by(r, named_director)]
    if named_writers:
        filtered_metadata = [r for r in filtered_metadata if written_by(r, named_writers)]
    if twist and "twist" not in leave_out:
        seed = next(m for m in metadata if m["Title"] == similar_to)
        length_fits = compare_length(twist, seed)
        if length_fits:
            filtered_metadata = [r for r in filtered_metadata if length_fits(r)]
        # What the length and the limits ("on netflix") don't already say
        if topic and not length_fits and not limits.only_limits:
            filtered_metadata = twist_candidates(topic, filtered_metadata)
    if excluded_emotions:
        emotion_exclusion_terms = {
            "dark": ["dark", "grim", "violent", "violence", "brutal", "serial killer"],
            "scary": ["scary", "horror", "ghost", "haunted", "creepy"],
            "sad": ["sad", "tragic", "tearjerker", "heartbreaking"],
            "intense": ["intense", "violent", "brutal", "suspense"],
        }
        excluded_terms = [
            term
            for emotion in excluded_emotions
            for term in emotion_exclusion_terms.get(emotion, [emotion])
        ]
        filtered_metadata = [
            r
            for r in filtered_metadata
            if not any(
                re.search(rf"\b{re.escape(term)}\b", text)
                for text in [
                    " ".join(
                        str(r.get(field, "")) for field in ["Title", "Genre", "Description", "keywords"]
                    ).lower()
                ]
                for term in excluded_terms
            )
        ]
    if re.search(r"\b(without|no|not|exclude|except)\s+zombies?\b", title.lower()):
        filtered_metadata = [
            r
            for r in filtered_metadata
            if "zombie"
            not in " ".join(
                str(r.get(field, "")) for field in ["Title", "Description", "keywords"]
            ).lower()
        ]

    # Nothing left: "Song Joong Ki thriller" has no exact match because none of his
    # dramas is a Thriller. Search again without that part of the query and say so.
    # Filters the visitor set and things they excluded stay strict.
    if not filtered_metadata and not leave_out:
        plan = fallback_plan(query_genre_filter, limits, bool(detected_actors or named_maker))
        if twist:
            plan = [{"twist"}, {"twist", *limits.labels}]
        for parts in plan:
            closest = recommend(**{**call_args, "leave_out": frozenset(parts)})
            if closest["recommendations"]:
                closest["no_exact_match"] = {
                    "genres": sorted(query_genre_filter) if "genres" in parts else [],
                    "years": limits.years_label if "years" in parts else None,
                    "episodes": limits.episodes_label if "episodes" in parts else None,
                    "other": [
                        label
                        for name, label in limits.labels.items()
                        if name in parts and name not in {"years", "episodes"}
                    ]
                    + ([f"like {similar_to} but {twist}"] if "twist" in parts else []),
                }
                return closest

    if "years" in leave_out:
        filtered_metadata = closest_to_limit(
            filtered_metadata, lambda r: limits.year_distance(drama_aired_years(r))
        )
    if "episodes" in leave_out:
        filtered_metadata = closest_to_limit(
            filtered_metadata, lambda r: limits.episode_distance(drama_episodes(r))
        )
    if "rating" in leave_out:
        filtered_metadata = closest_to_limit(filtered_metadata, lambda r: -drama_rating(r))

    # If no results after filtering, return empty
    if not filtered_metadata:
        return {
            "query": {"Title": title},
            "filters": {
                "genre": genre,
                "director": director,
                "publisher": publisher,
                "top_rated": top_rated,
                "description": description,
                "rating_value": rating_value,
                "rating_count": rating_count,
                "year": year,
                "keywords": keywords,
                "screenwriters": screenwriters,
                "sort_by": sort_by,
                "sort_order": sort_order,
                "similar_to": similar_to,
            },
            "recommendations": [],
            "message": "No dramas match your filters. Try broadening your search criteria.",
        }

    logger.debug(
        f"Filtered corpus: {len(filtered_metadata)} dramas (from {len(metadata)} total)"
    )

    # Create indices mapping for the filtered corpus
    title_to_original_idx = {m["Title"]: i for i, m in enumerate(metadata)}
    filtered_indices = [title_to_original_idx[m["Title"]] for m in filtered_metadata]

    # ---- Stage 4.2: Title resolution (use expanded query) ----
    drama = next(
        (m for m in filtered_metadata if m["Title"].lower() == title.lower()), None
    )
    if title.strip().lower() in ENDING_PHRASES:
        drama = None
    if not drama and title_resolution_match:
        # Reuse the high-confidence fuzzy match from Stage 4.1 if it survived filtering
        drama = next(
            (m for m in filtered_metadata if m["Title"] == title_resolution_match["Title"]),
            None,
        )
    resolved_title_match = drama or (
        None if trope_overrides_title else resolve_title_alias(title, filtered_metadata)
    )
    if resolved_title_match:
        drama = resolved_title_match
    high_confidence_fuzzy_match = None

    if (
        not drama
        and topic == title
        and not trope_overrides_title
        and intent == QueryIntent.VAGUE
        and not generic_quality_query
        and not detected_genres
        and not detected_actors
        and not entities.get("themes", [])
        and len(title.strip()) >= 8
    ):
        typo_candidates = [m for m in filtered_metadata if not is_special_or_meta_title(m)]
        typo_title_match, typo_title_source = resolve_typo_title(
            title, typo_candidates or filtered_metadata
        )
        if typo_title_match:
            drama = typo_title_match
            high_confidence_fuzzy_match = typo_title_match
            debug_info["resolved_title"] = drama.get("Title")
            debug_info["resolved_source"] = typo_title_source
            logger.debug(
                f"Typo title resolved: '{title}' -> '{drama['Title']}' ({typo_title_source})"
            )

    allow_high_confidence_fuzzy = intent in [QueryIntent.SPECIFIC_TITLE]
    if not drama and allow_high_confidence_fuzzy and not trope_overrides_title:
        filtered_titles = [m["Title"] for m in filtered_metadata]
        if filtered_titles:
            match, score, _ = process.extractOne(
                title, filtered_titles, scorer=fuzz.WRatio
            )
            if match and score >= 90:
                high_confidence_fuzzy_match = next(
                    (m for m in filtered_metadata if m["Title"] == match), None
                )
                drama = high_confidence_fuzzy_match
                debug_info["resolved_title"] = drama.get("Title")
                debug_info["resolved_source"] = f"fuzzy:{score:.1f}"
                logger.debug(
                    f"High-confidence title match: '{title}' -> '{match}' ({score:.1f}%)"
                )

    # Only try fuzzy matching for specific title searches, not genre/vague queries
    skip_fuzzy_intents = [
        QueryIntent.SIMILAR_TO,
        QueryIntent.GENRE_BROWSE,
        QueryIntent.VAGUE,
        QueryIntent.EMOTION_BASED,
        QueryIntent.TOP_RATED,
        QueryIntent.TRENDING,
        QueryIntent.YEAR_BASED,
        QueryIntent.ACTOR_BASED,
    ]

    if not drama and intent not in skip_fuzzy_intents and not trope_overrides_title:
        # Try fuzzy match only within filtered corpus and only for specific title searches
        filtered_titles = [m["Title"] for m in filtered_metadata]
        if filtered_titles:
            match, score, _ = process.extractOne(
                title, filtered_titles, scorer=fuzz.WRatio
            )
            if match and score >= 60:
                drama = next(
                    (m for m in filtered_metadata if m["Title"] == match), None
                )
                logger.debug(
                    f"Fuzzy match: '{title}' -> '{match}' (confidence: {score:.1f}%)".encode(
                        "utf-8", errors="replace"
                    ).decode(
                        "utf-8"
                    )
                )
                # Use expanded query for better semantic search
                query_text = f"{drama['Title']} {drama.get('Genre', '')} {drama.get('Description', '')} {drama.get('Cast', '')} {expanded_query}"
            else:
                logger.debug(f"No close match found for '{title}', using expanded query.")
                query_text = expanded_query  # Use expanded query
        else:
            query_text = expanded_query
    elif not drama:
        # For genre/vague queries, use expanded query directly
        if generic_quality_query:
            query_text = "highly rated popular acclaimed must watch korean drama"
        else:
            query_text = expanded_query
        logger.debug(f"Genre/vague query detected, using expanded query: '{query_text}'")
    else:
        query_text = f"{drama['Title']} {drama.get('Genre', '')} {drama.get('Description', '')} {drama.get('Cast', '')} {expanded_query}"

    title_similarity_mode = bool(drama) and not similar_to
    if title_similarity_mode:
        logger.debug(
            f"Title similarity mode: using '{drama['Title']}' as the seed drama and suppressing keyword-only matches"
        )
        # Same text rank_similar_dramas() embeds, so its encode is a cache hit.
        query_text = " ".join(str(drama.get(field, "")) for field in ["Genre", "keywords"])

    # ---- Stage 4.3: FAISS Semantic Search on filtered corpus ----
    # query_text is drama-metadata-derived (passage-like) whenever a seed drama was
    # resolved (fuzzy title match or title-similarity mode); otherwise it's genuine
    # user query text.
    encode_mode = "passage" if drama else "query"
    query_emb = cached_encode(query_text, mode=encode_mode)
    # Optimize search_k for better performance while maintaining accuracy
    # Only search within filtered corpus + small buffer
    search_k = min(
        len(filtered_metadata) + 20,
        max(top_n * 20, 200) if title_similarity_mode else max(top_n * 5, 50),
    )
    if limits or page_limits:
        # The few dramas of one year may all sit far down the full catalog's ranking.
        search_k = len(metadata)
    D_all, I_all = index.search(query_emb, search_k)

    # Filter FAISS results to only include filtered_metadata indices
    faiss_results = [
        (metadata[idx], float(score))
        for idx, score in zip(I_all[0], D_all[0])
        if idx < len(metadata) and idx in filtered_indices
    ][
        : top_n + 20
    ]  # Take top results from filtered set

    # ---- Stage 4.3: BM25 Lexical Search on filtered corpus ----
    # Get BM25 scores for all dramas, then filter. Skipped in title-similarity mode,
    # where its weight is 0 (it cost ~0.5 s per request on the seed's metadata text).
    bm25_results = []
    if not title_similarity_mode:
        bm25_scores_all = bm25.get_scores(query_text.split())
        bm25_results = [
            (metadata[idx], float(bm25_scores_all[idx])) for idx in filtered_indices
        ]
        bm25_results = sorted(bm25_results, key=lambda x: x[1], reverse=True)[: top_n + 20]

    # ---- Stage 4.4: Combine Results ----
    combined_scores = {}
    semantic_components = {}
    lexical_components = {}
    max_bm25 = max([score for _, score in bm25_results]) if bm25_results else 1
    if max_bm25 == 0:
        max_bm25 = 1

    semantic_weight = 1.0 if title_similarity_mode else alpha
    lexical_weight = 0.0 if title_similarity_mode else (1 - alpha)
    debug_info["semantic_weight"] = semantic_weight
    debug_info["bm25_weight"] = lexical_weight
    debug_info["search_mode"] = (
        "similar_to" if similar_to else "title_similarity" if title_similarity_mode else intent.value
    )

    for rec, score in faiss_results:
        semantic_score = semantic_weight * score
        semantic_components[rec["Title"]] = semantic_score
        combined_scores[rec["Title"]] = semantic_score
    if lexical_weight > 0:
        for rec, score in bm25_results:
            lexical_score = lexical_weight * (score / max_bm25)
            lexical_components[rec["Title"]] = lexical_score
            combined_scores[rec["Title"]] = combined_scores.get(rec["Title"], 0) + (
                lexical_score
            )

    # Apply genre boost if genres were detected
    if detected_genres:
        logger.debug(f"🚀 Applying genre boost for: {detected_genres}")
        for result_title, score in list(combined_scores.items()):
            candidate = next(
                (m for m in filtered_metadata if m["Title"] == result_title), None
            )
            if candidate:
                drama_genres = str(candidate.get("Genre", "")).lower()
                # Count matching genres
                matching_count = sum(
                    1 for g in detected_genres if g.lower() in drama_genres
                )

                if matching_count > 0:
                    # Higher boost for dramas matching ALL detected genres
                    if (
                        matching_count >= len(detected_genres)
                        and len(detected_genres) > 1
                    ):
                        boost = 1.6  # 60% boost for full match
                    else:
                        boost = 1.4  # 40% boost for partial match

                    # Additional boost for high-rated dramas (8.0+)
                    try:
                        rating = float(candidate.get("rating_value", 0))
                        if rating >= 8.5:
                            boost += 0.15  # Extra 15% for highly rated
                        elif rating >= 8.0:
                            boost += 0.1  # Extra 10% for good rating
                    except:
                        pass

                    combined_scores[result_title] = score * boost
                    logger.debug(
                        f"   ✓ Boosted: {result_title} ({matching_count}/{len(detected_genres)} genres, boost={boost:.2f})"
                    )

        detected_genre_set = {genre.lower() for genre in detected_genres}
        genre_prior_decay = 0.09 if generated_prior_mode_enabled() else 0.03
        matched_genre_combo_prior = False
        for genre_combo, prior_titles in iter_genre_combo_priors():
            if {genre.lower() for genre in genre_combo}.issubset(detected_genre_set):
                matched_genre_combo_prior = True
                add_prior_title_boosts(
                    combined_scores,
                    filtered_metadata,
                    prior_titles,
                    boost=PRIOR_WEIGHTS.get("genre_combo", 2.55),
                    decay=genre_prior_decay,
                )

        if fallback_genre_prior_mode_enabled() and not matched_genre_combo_prior:
            for genre_combo, prior_titles in iter_generated_genre_combo_priors():
                if {genre.lower() for genre in genre_combo}.issubset(detected_genre_set):
                    matched_genre_combo_prior = True
                    add_prior_title_boosts(
                        combined_scores,
                        filtered_metadata,
                        prior_titles,
                        boost=PRIOR_WEIGHTS.get("fallback_genre_combo", 0.85),
                        decay=0.08,
                    )

        use_single_genre_priors = not (
            generated_prior_mode_enabled()
            and matched_genre_combo_prior
            and len(detected_genres) > 1
        )
        if use_single_genre_priors:
            for detected_genre in detected_genres:
                prior_titles, prior_source = get_genre_prior_titles(detected_genre)
                if prior_titles:
                    genre_boost = (
                        PRIOR_WEIGHTS.get("fallback_genre", 0.65)
                        if prior_source == "fallback"
                        else PRIOR_WEIGHTS.get("genre", 2.2)
                    )
                    if has_specific_extra_prior and len(detected_genres) == 1:
                        genre_boost = min(
                            genre_boost,
                            PRIOR_WEIGHTS.get("specific_query_genre_cap", 0.9),
                        )
                    add_prior_title_boosts(
                        combined_scores,
                        filtered_metadata,
                        prior_titles,
                        boost=genre_boost,
                        decay=genre_prior_decay,
                    )
        else:
            logger.debug(
                "Generated combo prior matched; single generated genre priors skipped"
            )

        if hybrid_prior_mode_enabled():
            matched_generated_combo_prior = False
            for genre_combo, prior_titles in iter_generated_genre_combo_priors():
                if {genre.lower() for genre in genre_combo}.issubset(detected_genre_set):
                    matched_generated_combo_prior = True
                    add_prior_title_boosts(
                        combined_scores,
                        filtered_metadata,
                        prior_titles,
                        boost=PRIOR_WEIGHTS.get("hybrid_genre_combo", 0.95),
                        decay=0.08,
                    )

            if not (matched_generated_combo_prior and len(detected_genres) > 1):
                for detected_genre in detected_genres:
                    prior_titles = GENERATED_CALIBRATED_GENRE_INDEX.get(
                        detected_genre, []
                    )
                    if prior_titles:
                        add_prior_title_boosts(
                            combined_scores,
                            filtered_metadata,
                            prior_titles,
                            boost=PRIOR_WEIGHTS.get("hybrid_genre", 0.75),
                            decay=0.08,
                        )

        apply_generated_query_profile_boosts(
            combined_scores, filtered_metadata, title, detected_genres
        )

    detected_themes = entities.get("themes", [])
    if detected_themes:
        logger.debug(f"💡 Applying theme boost for: {detected_themes}")
        detected_theme_set = set(detected_themes)
        for theme_combo, prior_titles in iter_theme_combo_priors():
            if set(theme_combo).issubset(detected_theme_set):
                add_prior_title_boosts(
                    combined_scores,
                    filtered_metadata,
                    prior_titles,
                    boost=PRIOR_WEIGHTS.get("theme_combo", 3.1),
                )

        for detected_theme in detected_themes:
            prior_titles, prior_source = get_theme_prior_titles(detected_theme)
            if prior_titles:
                theme_boost = (
                    PRIOR_WEIGHTS.get("fallback_theme", 0.8)
                    if prior_source == "fallback"
                    else PRIOR_WEIGHTS.get("theme", 2.4)
                )
                add_prior_title_boosts(
                    combined_scores,
                    filtered_metadata,
                    prior_titles,
                    boost=theme_boost,
                )

        if hybrid_theme_prior_mode_enabled():
            for detected_theme in detected_themes:
                generated_prior_titles = GENERATED_CALIBRATED_THEME_INDEX.get(
                    detected_theme, []
                )
                if generated_prior_titles:
                    add_prior_title_boosts(
                        combined_scores,
                        filtered_metadata,
                        generated_prior_titles,
                        boost=PRIOR_WEIGHTS.get("hybrid_theme", 0.3),
                        decay=0.05,
                    )

        theme_keywords = {
            "north korea": ["north korea", "north korean", "defector", "dmz"],
            "food": ["restaurant", "food", "cooking", "chef", "culinary", "kitchen"],
            "time travel": ["time travel", "time slip", "time loop", "past life"],
            "contract marriage": ["contract marriage", "fake marriage", "marriage contract"],
            "rich ceo romance": ["rich ceo", "ceo", "chaebol", "rich boss"],
            "school bullying": [
                "school bullying",
                "bullying",
                "school violence",
                "bully revenge",
                "bullying revenge",
            ],
            "legal corruption": ["law firm", "corruption", "corrupt", "prosecutor"],
            "supernatural hotel": ["ghost", "supernatural", "hotel", "spirit"],
            "survival game": ["survival game", "survival", "deadly game", "game"],
            "startup workplace": ["startup", "start-up", "workplace", "office"],
            "healing slice of life": ["healing", "slice of life", "comfort", "everyday"],
            "revenge": ["revenge", "vengeance", "payback"],
            "medical": ["doctor", "hospital", "medical"],
            "law": ["lawyer", "attorney", "law", "court"],
        }
        for result_title, score in list(combined_scores.items()):
            candidate = next(
                (m for m in filtered_metadata if m["Title"] == result_title), None
            )
            if not candidate:
                continue
            searchable_text = " ".join(
                str(candidate.get(field, ""))
                for field in ["Title", "Genre", "Description", "keywords", "Cast"]
            ).lower()
            matching_theme_count = sum(
                1
                for theme in detected_themes
                if any(
                    keyword in searchable_text
                    for keyword in theme_keywords.get(theme, [])
                )
            )
            if matching_theme_count:
                combined_scores[result_title] = score * (
                    1.35 + 0.15 * matching_theme_count
                )

        if detected_genres:
            for result_title, score in list(combined_scores.items()):
                candidate = next(
                    (m for m in filtered_metadata if m["Title"] == result_title), None
                )
                if not candidate:
                    continue
                searchable_text = " ".join(
                    str(candidate.get(field, ""))
                    for field in ["Title", "Genre", "Description", "keywords"]
                ).lower()
                genre_match = any(
                    drama_matches_detected_genre(candidate, genre)
                    for genre in detected_genres
                )
                theme_match = any(
                    any(
                        keyword in searchable_text
                        for keyword in theme_keywords.get(theme, [])
                    )
                    for theme in detected_themes
                )
                if genre_match and theme_match:
                    combined_scores[result_title] = score * 1.35

    if detected_actors:
        logger.debug(f"⭐ Applying actor boost for: {detected_actors}")
        for detected_actor in detected_actors:
            prior_titles = ranked_actor_titles(detected_actor, filtered_metadata)[:20]
            if not prior_titles:
                prior_titles = get_actor_prior_titles(detected_actor)
            if prior_titles:
                add_prior_title_boosts(
                    combined_scores,
                    filtered_metadata,
                    prior_titles,
                    boost=PRIOR_WEIGHTS.get("actor", 2.35),
                )
            if hybrid_actor_prior_mode_enabled():
                generated_prior_titles = GENERATED_CALIBRATED_ACTOR_INDEX.get(
                    detected_actor.lower(), []
                )
                if generated_prior_titles:
                    add_prior_title_boosts(
                        combined_scores,
                        filtered_metadata,
                        generated_prior_titles,
                        boost=PRIOR_WEIGHTS.get("hybrid_actor", 1.0),
                        decay=0.05,
                    )

        for result_title, score in list(combined_scores.items()):
            candidate = next(
                (m for m in filtered_metadata if m["Title"] == result_title), None
            )
            if not candidate:
                continue
            actor_match_count = sum(plays_in(candidate, actor) for actor in detected_actors)
            if actor_match_count:
                combined_scores[result_title] = score * (1.25 + 0.2 * actor_match_count)

    if keywords:
        keyword_terms = keyword_filter_terms(keywords)
        prior_titles = keyword_prior_titles(keywords)
        if prior_titles:
            add_prior_title_boosts(
                combined_scores,
                filtered_metadata,
                prior_titles,
                boost=PRIOR_WEIGHTS.get("keyword", 2.0),
                decay=0.04,
            )

        for result_title, score in list(combined_scores.items()):
            candidate = next(
                (m for m in filtered_metadata if m["Title"] == result_title), None
            )
            if not candidate:
                continue
            keyword_text = str(candidate.get("keywords", "")).lower()
            matching_keyword_count = sum(term in keyword_text for term in keyword_terms)
            if matching_keyword_count:
                combined_scores[result_title] = score * (
                    1.25 + 0.15 * min(matching_keyword_count, 3)
                )

    active_extra_priors = [
        (category, term, prior_titles)
        for category, term, prior_titles in matched_extra_priors
        if not any(excluded in term for excluded in excluded_emotions)
        # The curated "2022" list spans all topics: "time travel 2022" already keeps
        # 2022 dramas only, and there the topic decides the order.
        and not (category in {"release_year", "episode_count"} and limits and not limits.only_limits)
    ]
    for category, term, prior_titles in active_extra_priors:
        extra_boost = PRIOR_WEIGHTS.get(f"{category}_prior", 1.45)
        if category in SPECIFIC_EXTRA_PRIOR_CATEGORIES:
            extra_boost = PRIOR_WEIGHTS.get(f"{category}_prior", 1.85)
        if category == "episode_count" and genre_filter_active:
            # The curated length lists span all genres; inside a genre, rank its own dramas.
            prior_titles = length_prior_titles(filtered_metadata, term) or prior_titles
        add_prior_title_boosts(
            combined_scores,
            filtered_metadata,
            prior_titles,
            boost=extra_boost,
            decay=0.06,
        )
    for _, _, trope_titles in matched_tropes:
        add_prior_title_boosts(
            combined_scores,
            filtered_metadata,
            trope_titles[:40],
            boost=PRIOR_WEIGHTS.get("trope_prior", 2.4),
            decay=0.03,
        )
    # No word matched any tag, trope or curated list: fall back to the tags
    # closest in meaning ("zombie drama" -> "zombies").
    if (
        not matched_tags
        and not matched_tropes
        and not detected_actors
        and not active_extra_priors
        and not any(get_theme_prior_titles(theme)[0] for theme in detected_themes)
        and TAG_PRIOR_MODE != "off"
        and SEMANTIC_TAG_MODE != "off"
    ):
        matched_tags = semantic_tag_matches(topic)
        if matched_tags:
            debug_info["semantic_tags"] = [phrase for phrase, _, _ in matched_tags]
    # A curated list for a longer phrase is more specific than a tag inside it:
    # "office romance" (relationship prior) beats the bare "office" tag.
    curated_phrases = [
        {tag_word_stem(w) for w in re.findall(r"[a-z0-9]+", term.lower())}
        for _, term, _ in active_extra_priors
    ]
    matched_tags = [
        (phrase, weight, titles)
        for phrase, weight, titles in matched_tags
        if not any(
            len(words) > len(phrase.split())
            and {tag_word_stem(w) for w in phrase.split()} <= words
            for words in curated_phrases
        )
    ]
    if matched_tags:
        add_prior_title_boosts(
            combined_scores,
            filtered_metadata,
            tag_prior_titles(matched_tags),
            boost=PRIOR_WEIGHTS.get("tag_prior", 2.3),
            decay=0.03,
        )
    if active_extra_priors:
        debug_info["extra_prior_terms"] = [
            f"{category}:{term}" for category, term, _ in active_extra_priors[:12]
        ]
        logger.debug(f"Extra priors applied: {debug_info['extra_prior_terms']}")

    generated_boosted_count = 0
    if detected_actors or detected_genres or detected_themes:
        for result_title, score in list(combined_scores.items()):
            multiplier = generated_index_boosts(
                result_title, detected_actors, detected_genres, detected_themes
            )
            if multiplier > 1.0:
                combined_scores[result_title] = score * multiplier
                generated_boosted_count += 1
        if generated_boosted_count:
            logger.debug(
                f"Generated index boosts applied to {generated_boosted_count} retrieved results"
            )

    # "best thriller of 2023" names a genre and a limit but no story: the curated genre
    # lists cover every year, so rank the dramas inside the limit by how many watched them,
    # after the curated picks for that year or length ("2024 drama").
    # The same goes for what is left after leaving things out ("romance without amnesia").
    only_exclusions = bool(exclusions) and set(re.findall(r"[a-z]+", topic)) <= FILLER
    if limits.only_limits or named_maker or only_exclusions or (
        (limits or page_limits)
        and genre_filter_active
        and not (matched_tags or matched_tropes or detected_actors)
    ):
        picks = [
            pick
            for category, _, prior_titles in active_extra_priors
            if category in {"release_year", "episode_count"}
            for pick in prior_titles
        ]
        # Few viewers is the point of "underrated", so there the rating decides, as it
        # does when no drama is rated as high as asked.
        order = drama_rating if limits.underrated or "rating" in leave_out else _watchers
        picks += [d["Title"] for d in sorted(filtered_metadata, key=order, reverse=True)[:40]]
        add_prior_title_boosts(
            combined_scores,
            filtered_metadata,
            list(dict.fromkeys(picks)),
            boost=3.0,
            decay=0.05,
        )

    elif exclusions and genre_filter_active and not (matched_tags or matched_tropes or detected_actors):
        # "romance without amnesia": well-known dramas after the curated ones, which are few
        # once the excluded ones are gone. Weak on purpose: stronger lowered real-world Hit@1.
        add_prior_title_boosts(
            combined_scores,
            filtered_metadata,
            [d["Title"] for d in sorted(filtered_metadata, key=_watchers, reverse=True)[:40]],
            boost=0.8,
            decay=0.02,
        )

    if generic_quality_query:
        add_prior_title_boosts(
            combined_scores,
            filtered_metadata,
            QUALITY_BROWSE_PRIOR_TITLES,
            boost=3.0,
            decay=0.05,
        )
        for result_title, score in list(combined_scores.items()):
            candidate = next(
                (m for m in filtered_metadata if m["Title"] == result_title), None
            )
            if candidate:
                combined_scores[result_title] = score + (
                    drama_quality_score(candidate) / 5.0
                )

    query_text_norm = title.lower()
    if re.search(r"\b(recent|new|latest|fresh|2024|2025)\b", query_text_norm):
        recent_picks = RECENT_DRAMA_PRIOR_TITLES
        if matched_tropes:
            # "new BL": the newest of the topic, not the best-known new dramas.
            on_topic = {name for _, _, names in matched_tropes for name in names}
            since = datetime.now().year - 1
            recent_picks = [
                d["Title"]
                for d in sorted(filtered_metadata, key=_watchers, reverse=True)
                if d["Title"] in on_topic and since <= drama_start_year(d) < 9999
            ]
        add_prior_title_boosts(
            combined_scores,
            filtered_metadata,
            recent_picks,
            boost=3.0,
            decay=0.06,
        )

    for query_key, prior_titles in QUERY_COMBO_PRIORS.items():
        # "sad romance" picks are not about how a drama ends.
        if ending_search and "ending" not in query_key:
            continue
        if query_matches_prior_term(query_text_norm, query_key):
            add_prior_title_boosts(
                combined_scores,
                filtered_metadata,
                prior_titles,
                boost=3.25,
                decay=0.06,
            )

    for (theme_name, genre_name), prior_titles in THEME_GENRE_COMBO_PRIORS.items():
        if theme_name in detected_themes and genre_name in detected_genres:
            add_prior_title_boosts(
                combined_scores,
                filtered_metadata,
                prior_titles,
                boost=4.5,
                decay=0.08,
            )

    # Sort by combined score (filters already applied in Stage 4.0)
    filtered = [
        next(m for m in filtered_metadata if m["Title"] == t)
        for t, _ in sorted(combined_scores.items(), key=lambda x: x[1], reverse=True)
    ]

    if (
        detected_genres
        and not detected_themes
        and not generic_quality_query
    ):
        filtered = [
            result
            for result in filtered
            if result.get("Title", "").strip().lower() not in BROAD_TITLE_NOISE
        ]

    # "sageuk romance" must be historical, "ghost romance" a romance: the best-known
    # dramas of only the other half come after those. Only for these pairs: asking every
    # drama to match every part lowered real-world Hit@1 (98% to 94%) and the dev topics.
    # Few leads are tagged as a judge: a description that says so counts too, after those.
    required = [lambda d, tags=tags: lead_has_job(d, tags) for tags in lead_jobs]
    genres_named = {g for g in detected_genres if g != "Drama"}
    # What the search is about, apart from its genres and limits ("time travel" 2022)
    topic_titles = {name for _, _, names in matched_tropes + matched_tags for name in names}
    topic_titles |= {
        canonical_title(pick)
        for category, _, picks in active_extra_priors
        if category in SPECIFIC_EXTRA_PRIOR_CATEGORIES
        for pick in picks
    }
    if exact_title_match or is_similar_query:
        required = []
    elif re.search(r"\bzombies?\b", topic.lower()):
        zombie_titles = {name for phrase, _, names in matched_tags if "zombie" in phrase for name in names}
        if zombie_titles:
            # Happiness (an infection) and Sweet Home (monsters) are not tagged Zombies.
            near = re.compile(r"zombie|infect|virus|monster", re.I)
            required.append(
                lambda d: d["Title"] in zombie_titles
                or bool(near.search(f"{d.get('Description', '')} {d.get('keywords', '')}"))
            )
    elif "Romance" in genres_named and matched_tropes:
        required.append(lambda d: drama_matches_detected_genre(d, "Romance"))
        required += [lambda d, names=set(names): d["Title"] in names for _, _, names in matched_tropes]
    elif len(genres_named) > 1 and genres_named & SETTING_GENRES and not matched_tags:
        required += [
            lambda d, options=SAME_WORLD.get(g, (g,)): any(drama_matches_detected_genre(d, o) for o in options)
            for g in genres_named
        ]
    elif named_maker and genres_named and not topic_titles:
        required += [lambda d, g=g: drama_matches_detected_genre(d, g) for g in genres_named]
    elif (limits or named_maker) and topic_titles:
        # "Kim Eun Sook revenge": The Glory before her romances
        required.append(lambda d: d["Title"] in topic_titles)
        required += [lambda d, g=g: drama_matches_detected_genre(d, g) for g in genres_named]
    elif genres_named & MIXERS and genres_named & SUBJECT_GENRES and genres_named <= MIXERS | SUBJECT_GENRES and not matched_tags:
        # "medical romance": Hospital Playlist isn't tagged Romance but belongs; Business
        # Proposal isn't medical and doesn't.
        required += [lambda d, g=g: drama_matches_detected_genre(d, g) for g in genres_named - MIXERS]
    elif len(genres_named) > 1 and not matched_tags and not matched_tropes and "Business" not in genres_named:
        # "romance thriller". Hand-picked dramas for the pair count too: Mouse and Signal
        # are crime thrillers without the Crime genre. Not Business: "office romance"
        # means Business Proposal, which isn't tagged with it either.
        named = {g.lower() for g in genres_named}
        pair_picks = {
            canonical_title(pick)
            for combo, picks in iter_genre_combo_priors()
            if {g.lower() for g in combo} == named
            for pick in picks
        }
        required.append(
            lambda d: d["Title"] in pair_picks
            or all(drama_matches_detected_genre(d, g) or d["Title"] in hand_picked_for(g) for g in genres_named)
        )
    if required:
        complete = [d for d in filtered_metadata if all(fits(d) for fits in required)]
        if lead_jobs:
            job_tags = set().union(*lead_jobs)
            complete.sort(
                key=lambda d: (
                    bool(job_tags & split_metadata_terms(d.get("keywords", ""))),
                    tag_centrality_score(d, job_tags),
                ),
                reverse=True,
            )
        else:
            # Curated and tagged picks keep their order; the rest go by how many watched them.
            def pick_score(d):
                score = combined_scores.get(d["Title"], 0)
                return score if score >= CURATED_SCORE else 0

            def genres_met(d):
                return sum(drama_matches_detected_genre(d, g) for g in genres_named)

            complete.sort(key=lambda d: (pick_score(d), genres_met(d), _watchers(d)), reverse=True)
        chosen = {d["Title"] for d in complete}
        filtered = complete + [d for d in filtered if d["Title"] not in chosen]
        if (limits or named_maker) and topic_titles and not lead_jobs:
            # Few dramas of one year are both about time travel and a romance: time travel
            # without the romance comes next, not any romance of that year.
            also = [d for d in filtered_metadata if d["Title"] in topic_titles and d["Title"] not in chosen]
            also.sort(key=_watchers, reverse=True)
            chosen |= {d["Title"] for d in also}
            filtered = complete + also + [d for d in filtered if d["Title"] not in chosen]

    # "romance with sad ending": the well-known romances must not outrank the sad endings.
    ending_picks = [
        canonical_title(pick)
        for category, term, prior_titles in active_extra_priors
        if category == "ending" and not re.search(r"happy|satisfying", term)
        for pick in prior_titles
    ]
    if ending_picks:
        rest = [d for d in filtered if d["Title"] not in ending_picks]
        if any(category == "ending" and re.search(r"sad|tragic|dies", term) for category, term, _ in active_extra_priors):
            # The hand-made list is short; dramas tagged as tearjerkers come next.
            sad = [
                d for d in filtered_metadata
                if d["Title"] not in ending_picks
                and SAD_TAGS & split_metadata_terms(d.get("keywords", ""))
                and "Comedy" not in str(d.get("Genre", ""))
            ]
            sad.sort(key=_watchers, reverse=True)
            names = {d["Title"] for d in sad}
            rest = sad + [d for d in rest if d["Title"] not in names]
        filtered = [d for d in filtered if d["Title"] in ending_picks] + rest
        settings = genres_named & SETTING_GENRES
        filtered.sort(key=lambda d: not all(drama_matches_detected_genre(d, g) for g in settings))

    # Apply popularity boost - push highly-rated dramas up in genre searches
    if detected_genres and not exact_title_match and not required and not ending_picks:

        def get_popularity_score(drama):
            try:
                rating = float(drama.get("rating_value", 0))
                return rating
            except:
                return 0

        # Sort by combined score but with rating as tiebreaker
        filtered = sorted(
            filtered,
            key=lambda r: (combined_scores.get(r["Title"], 0), get_popularity_score(r)),
            reverse=True,
        )

    # ---- EXACT TITLE INJECTION ----
    # If query matches a title exactly or closely, ensure it's at the top
    # Only titles that passed the explicit filters (genre, year, rating, ...) may be
    # pinned to the top; a filtered-out title must not come back at rank 1.
    allowed_record_ids = {id(record) for record in filtered_metadata}
    exact_match = next(
        (m for m in metadata if m["Title"].lower() == title.lower()), None
    )
    if exact_match and (
        id(exact_match) not in allowed_record_ids or title.strip().lower() in ENDING_PHRASES
    ):
        exact_match = None
    if exact_match and not title_similarity_mode:
        # Remove from current position if exists, then prepend
        filtered = [r for r in filtered if r["Title"] != exact_match["Title"]]
        filtered.insert(0, exact_match)
        logger.debug(f"✓ Exact title match injected: {exact_match['Title']}")

    alias_match = None if trope_overrides_title else resolve_title_alias(title, metadata)
    resolved_match = alias_match or high_confidence_fuzzy_match
    if not resolved_match and not exact_match and intent not in skip_fuzzy_intents:
        resolved_match = drama

    if resolved_match and id(resolved_match) not in allowed_record_ids:
        resolved_match = None
    if resolved_match and not title_similarity_mode:
        filtered = [r for r in filtered if r["Title"] != resolved_match["Title"]]
        filtered.insert(0, resolved_match)
        logger.debug(f"Title match injected: {resolved_match['Title']}")

    if title_similarity_mode:
        filtered = rank_similar_dramas(drama, filtered_metadata)
        filtered = apply_similar_title_priors(
            drama["Title"], filtered, filtered_metadata
        )
        filtered = lift_same_writer(drama, filtered)
        filtered, debug_info["franchise_titles"] = apply_franchise_priority(
            drama, filtered, filtered_metadata
        )
        debug_info["similar_prior_titles"] = get_similar_title_priors(drama["Title"])

    if seen_title_set:
        unseen = [r for r in filtered if r["Title"].lower() not in seen_title_set]
        seen = [r for r in filtered if r["Title"].lower() in seen_title_set]
        filtered = unseen + seen

    # Handle similar_to filter (requires FAISS search)
    if similar_to:
        # Find dramas similar to a given title within filtered metadata
        sim_drama = next(
            (
                m
                # The drama itself may not pass the filters or have what the search leaves out.
                for m in metadata
                if m["Title"].lower() == similar_to.lower()
            ),
            None,
        )
        if sim_drama:
            filtered = rank_similar_dramas(sim_drama, filtered_metadata)
            filtered = apply_similar_title_priors(
                sim_drama["Title"], filtered, filtered_metadata
            )
            filtered = lift_same_writer(sim_drama, filtered)
            filtered, debug_info["franchise_titles"] = apply_franchise_priority(
                sim_drama, filtered, filtered_metadata
            )
            debug_info["similar_prior_titles"] = get_similar_title_priors(
                sim_drama["Title"]
            )
            if franchise:
                names = {d["Title"] for d in franchise}
                filtered = franchise + [d for d in filtered if d["Title"] not in names]
                debug_info["franchise_titles"] = [d["Title"] for d in franchise]

    if "genres" in leave_out:
        filtered = closest_to_genres(filtered, ranking_genres(detected_genres, matched_tags, matched_tropes))
    if not limits.upcoming:
        filtered = sorted(filtered, key=lambda d: d["Title"] in SIDE_ENTRY_TITLES)
    if detected_actors:
        # Two well-known actors with one name: one person's dramas, then the other's.
        after = set().union(*(namesake_titles(actor, "after") for actor in detected_actors))
        filtered = sorted(filtered, key=lambda d: d["Title"] in after)

    if seen_title_set:
        unseen = [r for r in filtered if r["Title"].lower() not in seen_title_set]
        seen = [r for r in filtered if r["Title"].lower() in seen_title_set]
        filtered = unseen + seen

    # Sorting
    if sort_by:
        reverse = sort_order == "desc"

        def sortable_value(result):
            if sort_by in {"release_year", "date_published"}:
                return drama_start_date(result)
            field = "watchers" if sort_by == "popularity" else sort_by
            value = result.get(field, 0)
            if field in {"watchers", "rating_value", "rating_count", "episodes"}:
                try:
                    return float(value or 0)
                except (TypeError, ValueError):
                    return 0.0
            return str(value or "")

        filtered = sorted(
            filtered,
            key=sortable_value,
            reverse=reverse,
        )
    elif top_rated:
        filtered = sorted(
            filtered,
            key=lambda r: float(r.get("rating_value", r.get("score", 0)) or 0),
            reverse=True,
        )

    if not title_similarity_mode and not similar_to:
        filtered = collapse_franchises(filtered, max(top_n * 4, 20))

    should_diversify = (
        refresh
        and not sort_by
        and not top_rated
        and not title_similarity_mode
        and intent
        in [QueryIntent.GENRE_BROWSE, QueryIntent.VAGUE, QueryIntent.EMOTION_BASED]
    )
    if should_diversify and len(filtered) > top_n:
        rng = random.Random(f"{title}|{genre}|{refresh}")
        quality_pool_size = min(len(filtered), max(top_n * 4, 20))
        quality_pool = filtered[:quality_pool_size]
        fixed_head = quality_pool[: min(2, len(quality_pool))]
        shuffle_pool = quality_pool[len(fixed_head) :]
        rng.shuffle(shuffle_pool)
        filtered = fixed_head + shuffle_pool + filtered[quality_pool_size:]
        logger.debug(f"Applied browse refresh diversification: refresh={refresh}")

    # Copies: personalization and debug write per-request fields onto results,
    # and the records in `filtered` are the shared catalog dicts.
    # A signed-in user's taste may lift a good match from just below the cut, so
    # personalization sees more candidates and the list is cut to top_n after it.
    pool_size = top_n * PERSONALIZATION_POOL_FACTOR if personalized else top_n
    reranking = (
        RERANK_MODE in {"replace", "blend"} and use_reranker and reranker and not drama and not similar_to
    )
    if reranking and RERANK_SKIP == "tropes":
        reranking = not matched_tropes
    elif reranking and RERANK_SKIP in {"curated", "curated_tags"}:
        # Hand-built answers (trope, genre and theme lists, curated phrases) and
        # actor searches, which the reranker can't judge from the text it reads.
        curated = bool(
            matched_tropes
            or detected_actors
            or active_extra_priors
            or detected_themes
            or any(get_genre_prior_titles(g)[0] for g in detected_genres)
        )
        reranking = not (matched_tropes or detected_actors) and (
            not curated or (RERANK_SKIP == "curated_tags" and bool(matched_tags))
        )
    elif reranking and RERANK_SKIP == "matched":
        reranking = not (matched_tags or matched_tropes or active_extra_priors or detected_themes)
    if reranking:
        # The reranker may also lift a good match from just below the cut.
        pool_size = max(pool_size, RERANK_DEPTH)
    top_results = [dict(result) for result in filtered[:pool_size]]
    liked = (
        next((m for m in metadata if m["Title"].lower() == similar_to.lower()), None)
        if similar_to
        else drama if title_similarity_mode else None
    )
    if liked and not franchise:
        for result in top_results:
            result["reason"] = why_similar(liked, result)

    query_alias = title.lower().strip()
    canonical_alias_title = None if trope_overrides_title else TITLE_ALIASES.get(query_alias)
    if canonical_alias_title:
        aliased_results = []
        for result in top_results:
            if result.get("Title", "").lower() == canonical_alias_title.lower():
                result = result.copy()
                result["original_title"] = result["Title"]
                result["alias_title"] = title.strip()
                result["Title"] = title.strip()
            aliased_results.append(result)
        top_results = aliased_results

    if debug:
        for rank, result in enumerate(top_results, 1):
            result_title = result.get("original_title", result.get("Title", ""))
            semantic_score = semantic_components.get(result_title, 0.0)
            lexical_score = lexical_components.get(result_title, 0.0)
            retrieval_score = semantic_score + lexical_score
            final_score = combined_scores.get(result_title, retrieval_score)
            result["ranking_debug"] = {
                "rank_before_personalization": rank,
                "semantic_component": round(float(semantic_score), 6),
                "bm25_component": round(float(lexical_score), 6),
                "retrieval_score": round(float(retrieval_score), 6),
                "ranking_score": round(float(final_score), 6),
                "boost_delta": round(float(final_score - retrieval_score), 6),
            }

    # ---- Stage 4.5: Optional Reranking ----
    # Off by default (SEOULMATE_RERANK=replace|blend to test). Typed queries only:
    # title and similar-to searches keep their franchise/seed ordering.
    if reranking:
        try:
            rerank_candidates = top_results[:RERANK_DEPTH]
            # The words the user typed, like the training searches (not the expanded query).
            pairs = [[title, reranker_document(r)] for r in rerank_candidates]
            rerank_scores = reranker.predict(pairs)
            if RERANK_MODE == "blend":
                # Average of the two rank positions; ties keep the original order
                rerank_position = {
                    i: pos
                    for pos, i in enumerate(
                        sorted(range(len(rerank_candidates)), key=lambda i: -rerank_scores[i])
                    )
                }
                order = sorted(
                    range(len(rerank_candidates)),
                    key=lambda i: (i + RERANK_BLEND_WEIGHT * rerank_position[i], i),
                )
            else:
                order = sorted(
                    range(len(rerank_candidates)), key=lambda i: -rerank_scores[i]
                )
            # The first RERANK_KEEP_TOP places keep the search's own order.
            order = list(range(RERANK_KEEP_TOP)) + [i for i in order if i >= RERANK_KEEP_TOP]
            top_results = [rerank_candidates[i] for i in order] + top_results[RERANK_DEPTH:]
        except Exception as e:
            logger.warning(f"Reranking failed: {e}")

    # ---- Stage 4.6: PERSONALIZATION (Phase 2 - NEW!) ----
    personalization_info = None
    if personalized:
        try:
            # Load user profile
            profile_manager = get_profile_manager()
            user_profile = profile_manager.load_profile(user_id)

            # Apply personalized weighting
            personalization_engine = get_personalization_engine()

            # Adjust alpha based on user preferences (explore vs exploit)
            personalized_alpha = personalization_engine.calculate_user_specific_alpha(
                user_profile, alpha
            )

            # Apply personalized boosting to results
            top_results = personalization_engine.personalize_results(
                top_results, user_profile, apply_boosting=True
            )

            logger.debug(
                f"🎯 Personalization Applied: Alpha {alpha:.2f} → {personalized_alpha:.2f}"
            )
            logger.debug(f"   Boosted based on user preferences")

            # Prepare personalization info for frontend
            # Calculate average boost for reporting
            avg_boost = (
                sum(r.get("boost_multiplier", 1.0) for r in top_results)
                / len(top_results)
                if top_results
                else 1.0
            )
            boost_applied = any(
                r.get("boost_multiplier", 1.0) > 1.01 for r in top_results
            )

            personalization_info = {
                "applied": True,
                "boost_applied": boost_applied,
                "average_boost": avg_boost,
                "alpha_adjusted": abs(personalized_alpha - alpha) > 0.01,
                "original_alpha": alpha,
                "personalized_alpha": personalized_alpha,
                "top_genres": user_profile.get("preferences", {}).get("genres", {}),
                "top_actors": user_profile.get("preferences", {}).get("actors", {}),
                "persona": user_profile.get("persona", []),
                "total_interactions": user_profile.get("statistics", {}).get(
                    "total_interactions", 0
                ),
            }

        except Exception as e:
            logger.warning(f"Personalization failed: {e}")
            # Continue with non-personalized results
            personalization_info = {"applied": False}
    top_results = top_results[:top_n]

    if debug:
        for rank, result in enumerate(top_results, 1):
            ranking_debug = result.setdefault("ranking_debug", {})
            ranking_debug["final_rank"] = rank
            ranking_debug["personalization_multiplier"] = round(
                float(result.get("boost_multiplier", 1.0)), 6
            )
            ranking_debug["personalized_score"] = round(
                float(result.get("personalized_score", ranking_debug.get("ranking_score", 0.0))),
                6,
            )

    # ---- Stage 4.7: Analytics Logging (Phase 1) ----
    result_titles = [r["Title"] for r in top_results]

    _log_search(user_id, session_id, title, intent.value, result_titles, search_filters)

    # Build response with personalization info
    if debug:
        ranking_scores = []
        for rank, result in enumerate(top_results, 1):
            result_title = result.get("original_title", result.get("Title", ""))
            semantic_score = semantic_components.get(result_title, 0.0)
            lexical_score = lexical_components.get(result_title, 0.0)
            retrieval_score = semantic_score + lexical_score
            final_score = combined_scores.get(result_title, retrieval_score)
            score_debug = result.setdefault("ranking_debug", {})
            score_debug.update(
                {
                    "title": result.get("Title", result_title),
                    "final_rank": rank,
                    "semantic_component": round(float(semantic_score), 6),
                    "bm25_component": round(float(lexical_score), 6),
                    "retrieval_score": round(float(retrieval_score), 6),
                    "ranking_score": round(float(final_score), 6),
                    "boost_delta": round(float(final_score - retrieval_score), 6),
                    "personalization_multiplier": round(
                        float(result.get("boost_multiplier", 1.0)), 6
                    ),
                    "personalized_score": round(
                        float(result.get("personalized_score", final_score)), 6
                    ),
                }
            )
            ranking_scores.append(score_debug.copy())
        debug_info["ranking_scores"] = ranking_scores

    response = {
        "query": {"Title": title, "expanded": expanded_query},
        "analysis": {
            "intent": intent.value,
            "dynamic_alpha": dynamic_alpha,
            "confidence": analysis["confidence"],
            # Catalog people named in the query; the site links to their pages.
            "actors": catalog_people_named(analysis["entities"].get("actors", [])),
            "directors": [named_director] if named_director else [],
            "writers": [name.split("#")[0] for name in named_writers],
        },
        "filters": {
            "genre": genre,
            "director": director,
            "publisher": publisher,
            "top_rated": top_rated,
            "description": description,
            "rating_value": rating_value,
            "rating_count": rating_count,
            "year": year,
            "keywords": keywords,
            "screenwriters": screenwriters,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "similar_to": similar_to,
            "refresh": refresh,
            "seen_titles": "|".join(sorted(seen_title_set)),
            "debug": debug,
        },
        "recommendations": top_results,
    }
    # Title searches list dramas *like* the title and leave the title itself out
    # (issue #3). Return the resolved drama separately so the site can show it
    # as a "Top match" card; the recommendations list is unchanged.
    if title_similarity_mode:
        matched = {k: v for k, v in drama.items() if k != "ranking_debug"}
        if debug_info.get("resolved_title") == drama.get("Title"):
            source = str(debug_info.get("resolved_source") or "")
        else:
            source = "exact" if drama.get("Title", "").lower() == title.lower().strip() else ""
        if source in {"exact", "alias"}:
            matched["match_type"] = source
        elif source.startswith(("fuzzy", "typo")):
            matched["match_type"] = "close"
        else:
            # Loose fuzzy match (WRatio >= 60): shown as "Closest title" on the site
            matched["match_type"] = "loose"
        response["matched_drama"] = matched
    elif similar_to and liked and not franchise:
        response["similar_drama"] = dict(liked)
    if debug:
        response["debug"] = debug_info

    # Add personalization info if available
    if personalization_info:
        response["personalization"] = personalization_info
        response["personalization_info"] = (
            personalization_info  # For backward compatibility
        )

    # Cache result if not personalized
    if not personalized and not debug:
        filters_dict = {
            "genre": genre,
            "director": director,
            "publisher": publisher,
            **page_filters,
            "rating_value": rating_value,
            "rating_count": rating_count,
            "year": year,
            "top_rated": top_rated,
            "description": description,
            "keywords": keywords,
            "screenwriters": screenwriters,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "similar_to": similar_to,
            "refresh": refresh,
            "seen_titles": "|".join(sorted(seen_title_set)),
            "debug": debug,
        }
        cache_key = get_cache_key(title, top_n, genre, filters_dict)
        cache_result(cache_key, response)

    return response


# ======================================================
# STAGE 5 — API ROUTES
# ======================================================
@app.get("/")
def root():
    return {
        "message": "SeoulMate Kdrama Recommendation API v4.0 Phase 2 is running",
        "phase_1_features": [
            "Query Intent Detection",
            "Dynamic Weight Adjustment",
            "Query Expansion with Synonyms",
            "Click Tracking & Analytics",
            "Auto-Genre Detection",
        ],
        "phase_2_features": [
            "User Preference Learning",
            "Personalized Weighting (Genre, Actor, Director, Theme)",
            "User Taste Profiles",
            "Dynamic Alpha Adjustment",
            "Interaction-based Learning",
        ],
    }


@app.get("/auth/me", tags=["Authentication"])
def get_current_user(current_user: AuthenticatedUser = Depends(require_user)):
    """Return the identity carried by a verified Supabase access token."""
    return {"user": current_user.model_dump(mode="json")}


@app.get("/analyze")
def analyze_query(query: str = Query(..., description="Query to analyze")):
    """
    Analyze a query to detect intent, genres, and other entities.
    This is a lightweight endpoint for quick analysis without full recommendation.
    """
    try:
        analysis = query_analyzer.analyze(query)
        return {
            "query": query,
            "intent": (
                analysis["intent"].value
                if hasattr(analysis["intent"], "value")
                else str(analysis["intent"])
            ),
            "entities": analysis["entities"],
            "detected_genres": analysis["entities"].get(
                "genres", []
            ),  # For evaluation script
            "confidence": analysis.get("confidence", 0.8),
        }
    except Exception as e:
        logger.warning(f"Analysis failed: {e}")
        raise HTTPException(status_code=500, detail="Analysis failed")


def _has_profile(user_id: str) -> bool:
    try:
        return os.path.exists(get_profile_manager().get_profile_path(user_id))
    except ValueError:  # not a valid profile id
        return False


def _log_search(user_id, session_id, title, intent, result_titles, filters) -> None:
    """Log a search when the visitor sent IDs; logging never breaks a search."""
    if not (user_id and session_id):
        return
    try:
        search_id = analytics_tracker.log_search(
            user_id=user_id,
            query=title,
            intent=intent,
            results=result_titles,
            filters=filters,
            session_id=session_id,
        )
        logger.debug(f"📊 Search logged: {search_id}")
    except Exception as e:
        logger.warning(f"Analytics logging failed: {e}")


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _require_same_user(user_id: str, current_user: AuthenticatedUser) -> None:
    if str(current_user.id) != user_id:
        raise HTTPException(status_code=403, detail="Not allowed for this user")


@app.get("/recommend")
def get_recommendations(
    title: str = Query(..., max_length=200, description="Kdrama title or user query"),
    top_n: int = Query(5, ge=1, le=100, description="Number of recommendations"),
    genre: str = Query(None, description="Genre filter"),
    director: str = Query(None, description="Director filter"),
    publisher: str = Query(None, description="Publisher filter"),
    top_rated: bool = Query(False, description="Sort by top rating"),
    description: str = Query(None, description="Description keyword filter"),
    rating_value: float = Query(None, description="Minimum rating value"),
    rating_count: float = Query(None, description="Minimum rating count"),
    year: int = Query(None, description="Release year (matches dramas airing in that year)"),
    keywords: str = Query(None, description="Keywords filter"),
    screenwriters: str = Query(None, description="Screenwriters filter"),
    sort_by: str = Query(
        None,
        description="Sort by field (e.g., rating_value, watchers, release_year, episodes, duration)",
    ),
    sort_order: str = Query("desc", description="Sort order: asc or desc"),
    similar_to: str = Query(None, max_length=200, description="Find dramas similar to this title"),
    refresh: int = Query(0, description="Refresh token for varied browse results"),
    seen_titles: str = Query(None, description="Pipe-separated titles already shown to the user"),
    network: str = Query(None, max_length=40, description="Only this network, e.g. tvN or Netflix"),
    min_episodes: int = Query(None, ge=1, le=5000, description="At least this many episodes"),
    max_episodes: int = Query(None, ge=1, le=5000, description="At most this many episodes"),
    completed: bool = Query(False, description="Only dramas that have finished airing"),
    origin: Literal["webtoon", "novel", "true story"] = Query(None, description="Only dramas adapted from this"),
    debug: bool = Query(False, description="Include search routing/debug details"),
    user_id: str = Query(None, description="User ID for analytics (optional)"),
    session_id: str = Query(None, description="Session ID for analytics (optional)"),
    current_user: AuthenticatedUser | None = Depends(optional_user),
):
    """Main recommendation endpoint with advanced filters, sorting, and Phase 1 enhancements."""
    # Account IDs are public (community posts), so personalize for one only with its own token.
    if user_id and _is_uuid(user_id) and (
        current_user is None or str(current_user.id) != user_id
    ):
        user_id = None
    # Taste profiles belong to accounts: never personalize (or reveal a profile) without its token.
    personalize = bool(
        user_id and current_user is not None and str(current_user.id) == user_id
    )
    # Generate session ID if not provided
    if user_id and not session_id:
        import uuid

        session_id = f"session_{uuid.uuid4().hex[:8]}"

    return recommend(
        title,
        top_n,
        alpha=0.7,  # Will be overridden by dynamic alpha
        genre=genre,
        director=director,
        publisher=publisher,
        top_rated=top_rated,
        description=description,
        rating_value=rating_value,
        rating_count=rating_count,
        year=year,
        keywords=keywords,
        screenwriters=screenwriters,
        sort_by=sort_by,
        sort_order=sort_order,
        similar_to=similar_to,
        refresh=refresh,
        seen_titles=seen_titles,
        network=network,
        min_episodes=min_episodes,
        max_episodes=max_episodes,
        completed=completed,
        origin=origin,
        debug=debug,
        user_id=user_id,
        session_id=session_id,
        personalize=personalize,
    )


SUGGESTION_FIELDS = ("Title", "Release Years", "episodes", "drama_id", "image_id", "poster_thumbnail_url")


@app.get("/suggest", tags=["Dramas"])
def suggest_while_typing(q: str = Query(..., min_length=1, max_length=100, description="What is typed so far")):
    """Dramas and people whose name starts with (or has a word starting with) the typed text."""
    found = SUGGESTER.suggest(q)
    if re.search(r"[가-힣]", q) and not found["dramas"]:
        # Korean names the catalog has only in Latin letters: "도깨비", "박보영"
        title, person = KOREAN.title(q, typos=False), KOREAN.person(q)
        found["dramas"] = [m for m in metadata if m["Title"] == title][:1]
        found["people"] = found["people"] or ([{"name": person, "role": "Actor"}] if person else [])
    return {
        "dramas": [{field: drama.get(field) for field in SUGGESTION_FIELDS} for drama in found["dramas"]],
        "people": found["people"],
    }


@app.get("/people/similar", tags=["Dramas"])
def similar_actors(name: str = Query(..., min_length=1, max_length=100, description="Actor, as credited")):
    """Actors who play in the same kinds of drama in the same years, with their best-known drama."""
    return {
        "actors": [
            {"name": other, "known_for": {"Title": drama["Title"], "Release Years": drama.get("Release Years")}}
            for other, drama in SIMILAR_ACTORS.similar(one_spelling(name.strip()))
        ]
    }


@app.get("/dramas/{drama_title:path}", tags=["Dramas"])
def get_drama_details(
    drama_title: str,
    aired: str = Query(None, description="Optional aired range for duplicate titles"),
):
    """Return one drama record for the production frontend detail page."""
    matches = DRAMAS_BY_TITLE.get(_title_key(drama_title), [])
    if _title_key(aired):
        matches = [d for d in matches if _title_key(d.get("Release Years")) == _title_key(aired)]

    if not matches:
        raise HTTPException(status_code=404, detail=f"Drama '{drama_title}' not found")
    drama = matches[0].copy()
    drama["Image"] = drama.get("poster_original_url")
    return {"drama": drama}


# ======================================================
# ANALYTICS ENDPOINTS (Phase 1)
# ======================================================
class InteractionRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)
    drama_title: str = Field(min_length=1, max_length=200)
    interaction_type: Literal["click", "view_details", "watchlist_add", "watchlist_remove"]
    search_id: Optional[str] = Field(None, max_length=64)
    position: Optional[int] = Field(None, ge=0, le=1000)
    session_id: Optional[str] = Field(None, max_length=64)


@app.post("/analytics/interaction", tags=["Analytics"])
def log_interaction(
    request: InteractionRequest,
    current_user: AuthenticatedUser | None = Depends(optional_user),
):
    """
    Log user interaction with a drama
    Used for:
    - Click tracking
    - Implicit feedback
    - Recommendation improvement
    """
    # Guests log under their anonymous viewer id; an account id needs that account's token.
    if _is_uuid(request.user_id) and (
        current_user is None or str(current_user.id) != request.user_id
    ):
        raise HTTPException(status_code=403, detail="Not allowed for this user")
    try:
        analytics_tracker.log_interaction(
            user_id=request.user_id,
            drama_title=request.drama_title,
            action=request.interaction_type,
            search_id=request.search_id,
            position=request.position,
            session_id=request.session_id,
        )
        return {"status": "success", "message": "Interaction logged"}
    except Exception as e:
        logger.warning(f"Failed to log interaction: {e}")
        raise HTTPException(status_code=500, detail="Failed to log interaction")


# ======================================================
# USER PROFILE ENDPOINTS (Phase 2)
# ======================================================
@app.get("/profile/{user_id}", tags=["Personalization"])
def get_user_profile(user_id: str, current_user: AuthenticatedUser = Depends(require_user)):
    _require_same_user(user_id, current_user)
    """
    Get user's taste profile with preferences and statistics

    Returns:
    - Genre preferences with scores
    - Favorite actors and directors
    - Viewing patterns
    - User persona labels
    - Interaction statistics
    """
    try:
        profile_manager = get_profile_manager()
        user_profile = profile_manager.load_profile(user_id)

        # Get top preferences for easier consumption
        top_genres = profile_manager.get_top_preferences(user_id, "genres", top_n=10)
        top_actors = profile_manager.get_top_preferences(user_id, "actors", top_n=10)
        top_directors = profile_manager.get_top_preferences(
            user_id, "directors", top_n=5
        )
        top_themes = profile_manager.get_top_preferences(user_id, "themes", top_n=10)

        # Convert datetime strings to ensure JSON serialization
        import datetime

        def serialize_datetime(obj):
            if isinstance(obj, datetime.datetime):
                return obj.isoformat()
            return obj

        # Ensure all datetime fields are serialized
        if "created_at" in user_profile:
            user_profile["created_at"] = str(user_profile["created_at"])
        if "last_updated" in user_profile:
            user_profile["last_updated"] = str(user_profile["last_updated"])

        return {
            "user_id": user_id,
            "profile": user_profile,
            "top_preferences": {
                "genres": top_genres,
                "actors": top_actors,
                "directors": top_directors,
                "themes": top_themes,
            },
            # Stored profiles have no "persona" field, so this used to be [] for everyone;
            # fall back to the label worked out from the top genre ("Romance Fan", "New Viewer"...).
            "persona": user_profile.get("persona")
            or profile_manager._determine_persona(user_profile),
            "statistics": user_profile.get("statistics", {}),
        }
    except Exception as e:
        # Log the full error for debugging

        logger.exception("Failed to get user profile")
        raise HTTPException(status_code=500, detail="Failed to get user profile")


@app.post("/profile/{user_id}/rate", tags=["Personalization"])
def rate_drama(
    user_id: str,
    drama_title: str = Query(..., description="Title of the drama to rate"),
    rating: float = Query(..., ge=0.0, le=10.0, description="Rating from 0-10"),
    current_user: AuthenticatedUser = Depends(require_user),
):
    _require_same_user(user_id, current_user)
    """
    Rate a drama and update user preferences

    This will:
    - Update user's genre preferences
    - Update actor/director preferences
    - Adjust user's taste profile
    - Log the rating for analytics
    """
    try:
        # Find the drama in the metadata
        drama_data = None
        for drama in metadata:
            if drama.get("Title", "").lower() == drama_title.lower():
                drama_data = drama
                break

        if not drama_data:
            raise HTTPException(
                status_code=404, detail=f"Drama '{drama_title}' not found"
            )

        # Update user profile
        profile_manager = get_profile_manager()
        profile_manager.update_from_interaction(
            user_id=user_id,
            drama_data=drama_data,
            interaction_type="watched",
            rating=rating,
        )

        # Also log to analytics
        analytics_tracker.log_interaction(
            user_id=user_id,
            session_id=f"rating_{time.time()}",
            search_id=None,
            drama_title=drama_title,
            action="rating",
            position=None,
            metadata={"rating": rating},
        )

        return {
            "success": True,
            "message": f"Rating recorded: {drama_title} = {rating}/10",
            "user_id": user_id,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Failed to rate drama: {e}")
        raise HTTPException(status_code=500, detail="Failed to rate drama")


@app.delete("/profile/{user_id}", tags=["Personalization"])
def reset_user_profile(user_id: str, current_user: AuthenticatedUser = Depends(require_user)):
    _require_same_user(user_id, current_user)
    """
    Reset a user's profile (clear all preferences)

    Use this to:
    - Start fresh with recommendations
    - Clear test data
    - Reset after major preference changes
    """
    try:
        profile_manager = get_profile_manager()
        from pathlib import Path

        profile_path = Path(profile_manager.profiles_dir) / f"{user_id}.json"

        if profile_path.exists():
            profile_path.unlink()
            return {
                "success": True,
                "message": f"Profile reset for user {user_id}",
            }
        else:
            return {
                "success": True,
                "message": f"No profile found for user {user_id} (nothing to reset)",
            }
    except Exception as e:
        logger.warning(f"Failed to reset profile: {e}")
        raise HTTPException(status_code=500, detail="Failed to reset profile")


# ======================================================
# STAGE 6 — RUN LOCALLY
# ======================================================
if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("SEOULMATE_PORT", "8001"))
    reload_enabled = os.environ.get("SEOULMATE_RELOAD", "1") != "0"
    application = "app:app" if reload_enabled else app
    if not reload_enabled:
        for job in (warm_up, clean_logs_daily):
            threading.Thread(target=job, daemon=True).start()
    # log_config=None: uvicorn's lines go through setup_logging() as well.
    uvicorn.run(application, host="127.0.0.1", port=port, reload=reload_enabled, log_config=None)
