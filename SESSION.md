# Session notes: search accuracy and search faults

Where the December 2026 work stopped, so the next session can start from here.
Last updated 2026-12-28.

## Start here

1. **The Azure server still runs old code.** Checked on the live API on 2026-12-28 after a
   reported update: PR #20's code is not running (the debug output has no `query_limits`), and
   the live regression suite passes 66/76, failing only PR #20's year and episode cases. The
   last version confirmed live is `d142d0c` (PR #19). On the server, one at a time:
   - `cd ~/SeoulMate && git pull && git log --oneline -1` (must show `8ba1f15` or newer; if it
     complains about local changes, look at them first, don't force)
   - `sudo systemctl restart seoulmate-api` (up after about a minute)
   - `systemctl status seoulmate-api --no-pager | head -5` (the start time must be just now)
   No new packages or migrations for PR #20.
2. **Then test live:** `SEOULMATE_API_URL=https://seoulmate.indiasouthcentral.cloudapp.azure.com
   python tests/evaluation/search_regression_suite.py` should pass 76/76
   (91/91 once item 4 is merged).
3. Tick items 1, 2, 3 and 11 on issue #4.
4. **Item 4 is done on branch `claude/sweet-feynman-c0eg94`, not merged yet.** After merging, update
   the server as in step 1; the suite then has 91 cases (112 with items 5, 7 and 8). **Next work: item 9** (actor names that collide).

## State

- `main` is at `8ba1f15` (PRs #12 to #20 merged). Vercel has deployed the website from it.
- The live database is at migration `d9e1f4a7c3b6`.
- Not confirmed yet: saving and rating a drama on the live site while signed in (that migration
  locks those tables to the API), and the "No exact matches" label on the live website.

### Issue #4 (18 search faults)

| Item | Status |
|---|---|
| 1. Genre words that match nothing gave an empty page | Done and live (PR #19) |
| 2. One actor under two spellings | Done |
| 3 and 11. Years, decades and episode counts | Merged (PR #20), not live yet |
| 10. Typos and franchise names | Partly: `Reply series` still open |
| 17. Seasons crowding "like X", same writer | Partly |
| 4. Words mistaken for titles | Done on `claude/sweet-feynman-c0eg94`, not merged yet |
| 18. BL and webtoon data | Partly: BL works, webtoon still open |
| 5, 7, 8. "Without", "like X but Y", directors | Done on a branch after PR #22, not merged yet |
| 6. Korean-script searches | Done on `claude/korean-search`, not merged yet |
| 9, 12 to 16 | Open |

Small follow-ups found on the way:
- `Park Seo Joon drama` and `IU drama` hide their dramas without the "Drama" genre (What's Wrong with Secretary
  Kim, Hotel del Luna). Dropping that filter for all actors is one condition in `recommend()`, but lowers real-world
  Hit@1 98.1% → 94.2%, because the expected answers for those cases don't list the dramas it adds.
- `top dramas` still finds The King of Dramas.
- "completed" is not checked: `completed dramas from 2026` can show dramas still airing.
- A topic plus a year gets the year right but not always the topic: `time travel romance 2022`
  lists Business Proposal fourth.
- The closest dramas for a missed genre are in the usual order, not by how near they are to it.

### Other issues

- #17 (Vercel limits) is closed: `frontend-web/vercel.json` skips builds when the website didn't
  change (PR #18). The hourly usage alert can't be built, because Hobby has no usage data.
- #16 (hero poster WebP) is parked until the home page is reported or measured slow.

## Scores now (main)

| Metric | Score |
|---|---:|
| Overall accuracy | 81.13% (measured before PR #19; every part below is unchanged since) |
| Search P@3 / R@10 / MRR / NDCG@10 | 66.67% / 96.28% / 0.992 / 0.964 |
| Held-out topics P@5 / R@10 / Hit@1 | 72.4% / 33.6% / 76.2% |
| Held-out actors P@5 | 92.0% |
| Dev topics P@5 / R@10 / Hit@1 | 65.6% / 34.2% / 74.0% |
| Similar dramas P@5 / R@10 | 36.0% / 49.2% |
| Tropes P@5 / R@10 | 64.4% / 75.0% |
| Personalization (taste moved up) | 59.3% |
| Real-world searches | 52/52, Hit@1 98.1% |
| Regression suite | 123/123 |
| pytest | 158 passed |

Full history and everything tried: `tests/reports/search_quality_2026-12-27.md`.

## What changed (on by default)

- Years, decades and episode counts in a search are limits (`backend/query_limits.py`). When
  nothing fits, `recommend()` leaves out part of the query and returns the closest dramas with
  `no_exact_match` (`fallback_plan` in `backend/app.py`); Discover labels them.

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
   `meta.pkl` order (`catalog_index`), and set placeholder `SUPABASE_*` values. The columns
   needed: `id, catalog_index, title, image_id, watchers, poster_original_key,
   poster_thumbnail_key` (the poster keys can be any text). pytest needs the same variables once
   the model files are in place.
4. Start the API (`uvicorn app:app` in `backend/`), set `SEOULMATE_API_URL`, then run:
   `evaluate_accuracy.py`, `search_regression_suite.py`, `evaluate_heldout.py`,
   `evaluate_heldout.py` with `SEOULMATE_EVAL_CASES=tests/evaluation/dev_queries.json`,
   `evaluate_real_world_search.py`, and `evaluate_personalization.py` (needs `DATABASE_URL`).

   The API takes about a minute to load; an evaluator started earlier measures nothing. To compare
   with `main`, run a second API from a `git worktree` on another port. Without
   `evaluate_personalization.py`, `evaluate_accuracy.py` reports a higher overall score (86.59%).
   Python 3.13 has no torch 2.13 CPU build here; 2.16 gave the same scores.

The "SeoulMate" cloud environment can reach the live API over HTTPS, but not log in to the server.

## Next steps (after "Start here")

1. Continue issue #4 in its order: item 9 (actor names that collide), then the rest.
2. Weakest scores: held-out R@10 (32%) and similar dramas (36% / 49%). Both likely need a
   better-trained search model, which is best done on a GPU.
3. Reranker: only revisit with better training data. Version 2's combinations didn't help.
4. Similar dramas has only 15 test seeds; adding more would make its tuning more reliable.
