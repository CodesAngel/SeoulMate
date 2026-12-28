# Session notes: search accuracy and search faults

Where the December 2026 work stopped, so the next session can start from here.
Last updated 2026-12-28.

## Start here

1. **Update the Azure server.** PRs #27, #28 and #31 to #35 are merged. The website is live, but its new filters do
   nothing until the server has the new API. Suggestions while typing need it too (`/suggest`); without it the
   search box just shows none. No new packages or migrations.
2. Test live: `search_regression_suite.py` should pass 180/180 and `search_audit.py` 224/224.
3. Tick items 17 and 18 on issue #4. Items 1 to 16 are done, live and ticked.
4. Check "Where to watch" on a live drama page: it was only tested with sample data, because the TMDB key is on Vercel.
5. Actor pages (birthday, "Actors like X") are merged. Birthdays were only tested with sample data, for the same reason as item 4. "Actors like X" needs the server update (`/people/similar`).
6. The new look of My list, Taste, Community, Watch Together, Wrapped, Account and sign-in is merged. Tested with sample
   data only: please check it signed in on the live site.
   Finding posts by drama name needs the server update.
7. The new visitor features (CHANGELOG, "New for visitors") are merged. The server needs the migration `c3f7b1d8e256` (`python -m alembic upgrade head`) between `git pull` and the restart.
8. The 10-poster game with a score is on the branch `claude/admiring-fermat-yl0mrp`, not merged. No server update needed.
9. Open plans: #30 (security, package updates first) and #29 (fan recommendations for "like X").

To update the Azure server after a merge, one at a time:
- `cd ~/SeoulMate && git pull && git log --oneline -1` (if it complains about local changes,
  look at them first, don't force)
- `sudo systemctl restart seoulmate-api` (up after about a minute)
- `systemctl status seoulmate-api --no-pager | head -5` (the start time must be just now)

Then run both suites above with
`SEOULMATE_API_URL=https://seoulmate.indiasouthcentral.cloudapp.azure.com`. They only read, and can
run at the same time.

## State

- PRs #12 to #15 and #18 to #25 are merged, plus two poster fixes. `main` was at `05d02ea` after #25, and its
  tests pass. No pull request was open then.
- The live database is at migration `d9e1f4a7c3b6`.
- Not confirmed yet: saving and rating a drama on the live site while signed in (that migration
  locks those tables to the API), and the "No exact matches" label and the new link to a
  director's page in a browser.
- Please check: the "male lead dies" and sad-ending lists in `backend/ranking/config/ending_priors.json`
  were written by hand.

### Issue #4 (18 search faults)

| Item | Status |
|---|---|
| 1. Genre words that match nothing gave an empty page | Done and live (PR #19) |
| 2. One actor under two spellings | Done |
| 3 and 11. Years, decades and episode counts | Done and live (PR #20) |
| 17. Seasons crowding "like X", same writer | Done (PR #27), not live yet. Other seasons still come first on purpose |
| 4. Words mistaken for titles | Done and live (PR #22) |
| 18. BL and webtoon data | Done (PR #27), not live yet |
| 5, 7, 8. "Without", "like X but Y", directors | Done and live (PR #23) |
| 6. Korean-script searches | Done and live (PR #24) |
| 9, 10, 12 to 16 | Done and live (PR #25) |

Known limits of the PR #27 fixes:
- 601 dramas have no writer in the dataset, so they never count as "same writer" and a writer search misses them.
- `actor_namesakes.json` and `writer_namesakes.json` are snapshots: run `scripts/find_namesakes.py` after a catalog release (it needs the
  scraper's saved pages and `lxml`).
- When a year has too few dramas on a topic, the rest of the list is other dramas of that year.
- "Reply 1988 but in a hospital" misses Hospital Playlist, which isn't tagged as set in a hospital.

### Other issues

- #17 (Vercel limits) is closed: `frontend-web/vercel.json` skips builds when the website didn't
  change (PR #18). The hourly usage alert can't be built, because Hobby has no usage data.
- #16 (hero poster WebP) is parked until the home page is reported or measured slow.

## Scores now (with PR #27 and search by writer)

| Metric | Score |
|---|---:|
| Overall accuracy | 81.58% |
| Search P@3 / R@10 / MRR / NDCG@10 | 66.67% / 96.28% / 0.992 / 0.964 |
| Held-out topics P@5 / R@10 / Hit@1 | 72.4% / 34.5% / 76.2% |
| Held-out actors P@5 | 92.0% |
| Dev topics P@5 / R@10 / Hit@1 | 69.6% / 37.6% / 78.0% |
| Similar dramas P@5 / R@10 | 36.0% / 49.2% |
| Tropes P@5 / R@10 | 64.4% / 76.0% |
| Personalization (taste moved up) | 61.5% |
| Real-world searches | 52/52, Hit@1 98.1% |
| Regression suite | 180/180 |
| Search audit (`search_audit.py`) | 224/224; 84% on wordings never tuned for (blind round of 43) |
| pytest | 238 passed |

Full history and everything tried: `tests/reports/search_quality_2026-12-27.md`.

## What changed (on by default)

- `recommend()` first works out what a search means: Korean is rewritten in English
  (`backend/korean.py`), then directors, things to leave out and the "but ..." of "like X but ..." are
  split off (`backend/query_parts.py`), then limits (`backend/query_limits.py`: years, episodes,
  rating, network, "underrated", "upcoming"). `debug=true` shows `translated`, `director`, `twist` and
  `query_limits`.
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
2. Make a Python 3.12 venv with torch 2.13 (`download.pytorch.org` is blocked here; plain `torch==2.13.0`
   from PyPI works), `backend/requirements-server.txt`, pytest and
   httpx.
3. Create a SQLite catalog database for `DATABASE_URL`, with the `dramas` table matching
   `meta.pkl` order (`catalog_index`), and set placeholder `SUPABASE_*` values. The columns
   needed: `id, catalog_index, title, image_id, watchers, poster_original_key,
   poster_thumbnail_key` (the poster keys can be any text). pytest needs the same variables once
   the model files are in place.
4. Start the API (`uvicorn app:app` in `backend/`), set `SEOULMATE_API_URL`, then run:
   `evaluate_accuracy.py`, `search_regression_suite.py`, `search_audit.py`, `evaluate_heldout.py`,
   `evaluate_heldout.py` with `SEOULMATE_EVAL_CASES=tests/evaluation/dev_queries.json`,
   `evaluate_real_world_search.py`, and `evaluate_personalization.py` (needs `DATABASE_URL`).

   The evaluators can all run at the same time against one API: everything takes about a minute.
   The API needs a moment to load; an evaluator started earlier measures nothing. To compare
   with `main`, run a second API from a `git worktree` on another port. Without
   `evaluate_personalization.py`, `evaluate_accuracy.py` reports a higher overall score (86.59%).
   Python 3.13 has no torch 2.13 CPU build here; 2.16 gave the same scores.

The "SeoulMate" cloud environment can reach the live API over HTTPS, but not log in to the server.

## Next steps (after "Start here")

1. "romance" alone is read as the 2002 drama Romance and shows "Dramas like Romance".
2. Weakest scores: held-out R@10 (34.5%) and similar dramas (36% / 49%). Both likely need a
   better-trained search model, which is best done on a GPU.
3. Reranker: only revisit with better training data. Version 2's combinations didn't help.
4. Similar dramas has only 15 test seeds; adding more would make its tuning more reliable.
