# Session notes: search accuracy work

Where the December 2026 accuracy work stopped, so the next session can start from here.
Last updated 2026-12-28.

## State

- `main` is at `24f3614` with PRs #12, #13 and #14 merged. Tests pass on it.
- **Not deployed.** The Azure server still runs the code from before these PRs. To deploy:
  `cd ~/SeoulMate && git pull`, then `sudo systemctl restart seoulmate-api`. No new model files
  are needed: the reranker stays off.
- A "Catalog update" workflow run on `main` (commit `7829f29`) is waiting, probably for an
  approval. It is unrelated to this work.

## Scores now (main)

| Metric | Score |
|---|---:|
| Overall accuracy | 81.13% (honest; was reported as 89.27%) |
| Search P@3 / R@10 / MRR / NDCG@10 | 66.67% / 96.28% / 0.992 / 0.964 |
| Held-out topics P@5 / R@10 / Hit@1 | 70.0% / 32.4% / 73.8% |
| Held-out actors P@5 | 92.0% |
| Dev topics P@5 / R@10 / Hit@1 | 65.6% / 34.2% / 74.0% |
| Similar dramas P@5 / R@10 | 36.0% / 49.2% |
| Tropes P@5 / R@10 | 64.4% / 75.0% |
| Personalization (taste moved up) | 59.3% |
| Real-world searches | 52/52, Hit@1 98.1% |
| Regression suite | 59/59 |
| pytest | 41 passed |

Full history and everything tried: `tests/reports/search_quality_2026-12-27.md`.

## What changed (on by default)

- Honest evaluation: failures count as misses, a real personalization test
  (`tests/evaluation/evaluate_personalization.py`), and a 50-search dev set
  (`tests/evaluation/dev_queries.json`).
- Topic search: semantic tag threshold, the genre filter keeps tag/trope matches, and the
  "long family drama" fix.
- Personalization: library ratings and watchlist saves feed the taste profile
  (`user_library.taste_listener` → `record_library_taste` in `backend/app.py`); genres and
  tags weighted by rarity; already-rated dramas come after new ones.
- Similar dramas: tag-position overlap, reverse tag overlap, and meaning, popularity and
  rating weights (`seed_similarity_scorer` in `backend/app.py`).

## Reranker (off; decided to keep it off)

- Model `cross-enc-topics`: fine-tuned from `cross-encoder/ms-marco-MiniLM-L-6-v2` on topic
  searches (`step4 --mode topics`, `step5 --loss bce`, 1 epoch). It is in the private HF
  model repo `mehmoodulhaq570/seoulmate-sbert`, folder `cross-enc-topics/`. Production still
  has `cross-enc-excellent`.
- With it on (`SEOULMATE_RERANK=blend`; the defaults are depth 20, keep top 3, blend weight
  0.5, skip `curated_tags`): held-out topic P@5 70.0% → 75.2%, but search NDCG@10
  0.964 → 0.960 on five curated searches. A hand check of those five came out 2 better,
  1 mixed, 2 slightly worse. Searches it reranks take about 160 ms longer at 160 tokens
  (`{"max_length": 160}` in the model folder's `seoulmate_reranker.json`), and about 280 ms
  longer at 256.
- Version 2, which added two-tag and genre + tag training searches (`step4 --combos`),
  lowered dev R@10, so it was dropped and not uploaded.

## Rules we work by

- Strict no-regression: a change is kept only if no score drops.
- Never tune on the held-out set. Tune on the dev set, and on similar-drama seeds 1–8 (check
  on seeds 9–15).
- One commit per change, with honest before/after numbers in the README, CHANGELOG and
  report.

## How to measure again (fresh cloud session)

The local setup was in a temporary folder and is gone. To rebuild it:

1. Download the search model from the HF model repo into `training/models/sbert-finetuned-full`
   (leave out `cross-enc-topics/*`), and the index from the HF dataset
   `mehmoodulhaq570/seoulmate-catalog-state` into `training/faiss_index/`.
   An HF token is saved on the "SeoulMate" cloud environment.
2. Make a Python venv with torch 2.13 (CPU), `backend/requirements-server.txt`, pytest and
   httpx.
3. Create a SQLite catalog database for `DATABASE_URL`, with the `dramas` table matching
   `meta.pkl` order (`catalog_index`), and set placeholder `SUPABASE_*` values.
4. Start the API (`uvicorn app:app` in `backend/`), set `SEOULMATE_API_URL`, then run:
   `evaluate_accuracy.py`, `search_regression_suite.py`, `evaluate_heldout.py`,
   `evaluate_heldout.py` with `SEOULMATE_EVAL_CASES=tests/evaluation/dev_queries.json`,
   `evaluate_real_world_search.py`, and `evaluate_personalization.py` (needs `DATABASE_URL`).

## Next steps (suggested)

1. Deploy `main` to the Azure server and spot-check a few searches.
2. Weakest scores: held-out R@10 (32%) and similar dramas (36% / 49%). Both likely need a
   better-trained search model, which is best done on a GPU.
3. Reranker: only revisit with better training data. Version 2's combinations didn't help.
4. Similar dramas has only 15 test seeds; adding more would make its tuning more reliable.
