"""
Generate labeled data (query, doc_text, label) for cross-encoder fine-tuning.

Heuristics used:
- Queries: take 'Title' fields from metadata (or first N rows)
- For each query, retrieve top_k candidates from FAISS index
- Label = 1 if candidate's Title (from metadata) exactly matches the query (case-insensitive)
  otherwise label = 0. This produces weak supervision; you can refine labels manually.

--mode topics (recommended) builds topic searches instead: each MyDramaList tag on at
least --min_dramas dramas becomes searches such as "revenge drama"; candidates are the
search model's top --topk hits plus the tag's most-watched dramas; a candidate counts as
relevant when the tag is among its first 15 tags (what the reranker reads), irrelevant
when it doesn't carry the tag, and is left out when the tag sits further down its list.
Tags and genres the held-out and dev evaluation sets grade on are excluded, so those
sets stay independent of training. doc_text is backend/rerank_text.py's text, the same
the API gives the reranker.

Output: CSV with columns: query,doc_text,label,true_id,candidate_id

Usage:
  python step4_generate_reranker_data.py --mode topics --output training/training_data/reranker_topics.csv
  python step4_generate_reranker_data.py --index training/faiss_index/index.faiss --meta training/faiss_index/meta.pkl --output reranker_train.csv --topk 50 --num_queries 500

"""

import argparse
import csv
import json
import os
import pickle
import random
import re
import sys

import faiss
from sentence_transformers import SentenceTransformer

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TRAINING_ROOT = os.path.dirname(SCRIPT_DIR)
PROJECT_ROOT = os.path.dirname(TRAINING_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "backend"))
from rerank_text import MAX_TAGS, reranker_document  # noqa: E402

EVAL_SETS = [
    os.path.join(PROJECT_ROOT, "tests", "evaluation", name)
    for name in ("heldout_queries.json", "dev_queries.json")
]
FORMAT_TAGS = {
    "ai-generated content", "web release", "short length series", "filmed vertically",
    "adapted from a webtoon", "adapted from a web novel", "adapted from a novel", "remake",
    "web series", "miniseries", "multiple mains", "multiple couples", "age gap [real life]",
}
ROLE_SUFFIX = re.compile(
    r"\s+(male lead|female lead|supporting character|setting|relationship|lead)$"
)
PARTIAL_LABEL = 0.3
COMBO_MIN_DRAMAS = 4
PAIR_TEMPLATES = ["{a} {b} drama", "{a} and {b}", "drama with {a} and {b}", "{a} with {b}"]
GENRE_TEMPLATES = ["{g} {p}", "{p} {g} drama", "{g} drama with {p}"]
TEMPLATES = [
    "{p} drama", "drama about {p}", "{p}", "kdrama with {p}", "a story about {p}",
    "shows with {p}", "{p} korean drama", "something with {p}",
]


def split_terms(value):
    return [t.strip() for t in str(value or "").split(",") if t.strip()]


def evaluation_terms():
    """Tags and genres the held-out and dev sets grade on (never trained on)."""
    terms = set()
    for path in EVAL_SETS:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for case in json.load(f)["cases"]:
                for group in case.get("match", []):
                    terms.update(t.lower() for t in group.get("tags", []) + group.get("genres", []))
    return terms


def topic_rows(metadata, index, encoder, topk, min_dramas, queries_per_tag, seed, combos=0):
    rng = random.Random(seed)
    excluded = evaluation_terms() | FORMAT_TAGS
    tag_lists = [[t.lower() for t in split_terms(m.get("keywords"))] for m in metadata]
    members = {}
    for i, tags in enumerate(tag_lists):
        for tag in tags:
            members.setdefault(tag, []).append(i)
    watchers = [float(str(m.get("watchers") or 0).replace(",", "") or 0) for m in metadata]
    tags = sorted(t for t, ids in members.items() if len(ids) >= min_dramas and t not in excluded)
    queries = []
    for tag in tags:
        phrase = ROLE_SUFFIX.sub("", tag).strip()
        if not phrase:
            continue
        for template in rng.sample(TEMPLATES, queries_per_tag):
            queries.append((tag, template.format(p=phrase)))
    print(f"{len(tags)} tags ({len(excluded)} evaluation/format terms excluded), {len(queries)} queries")
    # Each search: (query, required terms, id). A term is ("tag", name) or ("genre", name).
    searches = [(query, [("tag", tag)], tag) for tag, query in queries]
    if combos:
        searches += combo_searches(rng, metadata, tag_lists, members, tags, excluded, combos)
    print(f"{len(searches)} searches in all")
    genre_sets = [{g.lower() for g in split_terms(m.get("Genre"))} for m in metadata]

    def holds(term, cand, strong):
        kind, name = term
        if kind == "genre":
            return name in genre_sets[cand]
        tags_of = tag_lists[cand]
        return name in (tags_of[:MAX_TAGS] if strong else tags_of)

    def must_have(term):
        kind, name = term
        if kind == "genre":
            return [i for i, g in enumerate(genre_sets) if name in g]
        return members.get(name, [])

    emb = encoder.encode([q for q, _, _ in searches], convert_to_numpy=True, show_progress_bar=True)
    faiss.normalize_L2(emb)
    _, hits = index.search(emb, topk)
    documents = {}
    rows = []
    for (query, terms, search_id), ids in zip(searches, hits):
        full = set.intersection(*(set(must_have(t)) for t in terms))
        popular = sorted(full, key=lambda i: -watchers[i])[:5]
        candidates = list(dict.fromkeys([int(i) for i in ids if i >= 0] + popular))
        for cand in candidates:
            strong = sum(holds(t, cand, True) for t in terms)
            weak = sum(holds(t, cand, False) for t in terms)
            if strong == len(terms):
                label = 1.0
            elif weak > strong:
                continue  # a term only far down the tag list: neither clearly in nor out
            elif strong:
                label = PARTIAL_LABEL  # matches part of the search
            else:
                label = 0.0
            if cand not in documents:
                documents[cand] = reranker_document(metadata[cand])
            rows.append(
                {"query": query, "doc_text": documents[cand], "label": label,
                 "true_id": search_id, "candidate_id": cand}
            )
    return rows


def combo_searches(rng, metadata, tag_lists, members, tags, excluded, count):
    """Two tags ("revenge and romance") and genre + tag ("comedy amnesia") searches."""
    # Tags that read badly inside a longer search: "[real life]" notes, and roles that
    # shrink to one vague word ("nice male lead" -> "nice").
    eligible = {
        t for t in tags
        if "[" not in t and not (ROLE_SUFFIX.search(t) and len(phrase(t).split()) == 1)
    }
    pair_counts = {}
    for tags_of in tag_lists:
        top = [t for t in tags_of[:MAX_TAGS] if t in eligible]
        for i, a in enumerate(top):
            for b in top[i + 1:]:
                key = tuple(sorted((a, b)))
                pair_counts[key] = pair_counts.get(key, 0) + 1
    pairs = sorted(k for k, n in pair_counts.items() if n >= COMBO_MIN_DRAMAS)
    genre_counts = {}
    for m, tags_of in zip(metadata, tag_lists):
        for g in split_terms(m.get("Genre")):
            g = g.lower()
            if g in excluded:
                continue
            for t in tags_of[:MAX_TAGS]:
                if t in eligible:
                    genre_counts[(g, t)] = genre_counts.get((g, t), 0) + 1
    genre_tags = sorted(k for k, n in genre_counts.items() if n >= COMBO_MIN_DRAMAS)
    out = []
    for a, b in rng.sample(pairs, min(count, len(pairs))):
        pa, pb = phrase(a), phrase(b)
        query = rng.choice(PAIR_TEMPLATES).format(a=pa, b=pb)
        out.append((query, [("tag", a), ("tag", b)], f"{a} + {b}"))
    for g, t in rng.sample(genre_tags, min(count, len(genre_tags))):
        query = rng.choice(GENRE_TEMPLATES).format(g=g, p=phrase(t))
        out.append((query, [("genre", g), ("tag", t)], f"{g} + {t}"))
    print(f"{len(pairs)} tag pairs, {len(genre_tags)} genre+tag pairs available")
    return out


def phrase(tag):
    return ROLE_SUFFIX.sub("", tag).strip() or tag


def load_metadata(meta_path):
    with open(meta_path, "rb") as f:
        return pickle.load(f)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--index",
        default=os.path.join(TRAINING_ROOT, "faiss_index", "index.faiss"),
    )
    parser.add_argument(
        "--meta", default=os.path.join(TRAINING_ROOT, "faiss_index", "meta.pkl")
    )
    parser.add_argument(
        "--model",
        default=os.path.join(TRAINING_ROOT, "models", "sbert-finetuned-full"),
    )
    parser.add_argument("--output", default="reranker_train.csv")
    parser.add_argument("--mode", choices=["titles", "topics"], default="titles")
    parser.add_argument("--min_dramas", type=int, default=8)
    parser.add_argument("--queries_per_tag", type=int, default=2)
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument(
        "--combos", type=int, default=0,
        help="topics mode: also this many two-tag and this many genre+tag searches",
    )
    parser.add_argument("--topk", type=int, default=50)
    parser.add_argument("--num_queries", type=int, default=500)
    args = parser.parse_args()

    assert os.path.exists(args.index), f"Index not found: {args.index}"
    assert os.path.exists(args.meta), f"Meta not found: {args.meta}"

    metadata = load_metadata(args.meta)
    print(f"Loaded metadata: {len(metadata)} items")

    idx = faiss.read_index(args.index)

    # Load encoder for generating query embeddings
    encoder = SentenceTransformer(args.model)

    if args.mode == "topics":
        out_rows = topic_rows(
            metadata, idx, encoder, args.topk, args.min_dramas, args.queries_per_tag, args.seed,
            args.combos,
        )
        positives = sum(r["label"] == 1 for r in out_rows)
        partial = sum(0 < r["label"] < 1 for r in out_rows)
        print(f"Writing {len(out_rows)} rows ({positives} relevant, {partial} partial) to {args.output}")
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=["query", "doc_text", "label", "true_id", "candidate_id"]
            )
            writer.writeheader()
            writer.writerows(out_rows)
        return

    num_q = min(args.num_queries, len(metadata))
    queries = [
        (i, metadata[i].get("Title") or metadata[i].get("title") or "")
        for i in range(num_q)
        if (metadata[i].get("Title") or metadata[i].get("title") or "")
    ]
    print(f"Using {len(queries)} queries for generation")

    q_texts = [q for _, q in queries]
    q_emb = encoder.encode(q_texts, convert_to_numpy=True, show_progress_bar=True)
    faiss.normalize_L2(q_emb)

    D, I = idx.search(q_emb, args.topk)

    out_rows = []
    for (qid, qtext), ids in zip(queries, I):
        q_title_norm = qtext.strip().lower()
        for cand_id in ids:
            cand_meta = metadata[cand_id]
            cand_title = cand_meta.get("Title") or cand_meta.get("title") or ""
            cand_text = (
                cand_meta.get("content") or cand_meta.get("Content") or cand_title
            )
            label = 1 if cand_title.strip().lower() == q_title_norm else 0
            out_rows.append(
                {
                    "query": qtext,
                    "doc_text": cand_text,
                    "label": label,
                    "true_id": qid,
                    "candidate_id": cand_id,
                }
            )

    print(f"Writing {len(out_rows)} rows to {args.output}")
    with open(args.output, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["query", "doc_text", "label", "true_id", "candidate_id"]
        )
        writer.writeheader()
        for r in out_rows:
            writer.writerow(r)

    print("Done")


if __name__ == "__main__":
    main()
