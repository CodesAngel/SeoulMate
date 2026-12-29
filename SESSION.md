# Session notes: search, website and what is next

Where the December 2026 work stopped, so the next session can start from here.
Last updated 2026-12-29.

## Start here

**The server waits for an update.** The ten production changes are merged (PR #39, 2026-12-29) and the website is live with them,
but the Azure server still runs the code from before, with the live database at migration `c3f7b1d8e256` (the update brings
`e4b9c2a7d615`). Until then the Report button fails, and the request limits, compression, timeouts and new logs are not active.
Before that, the last live test was on 2026-12-28: `search_regression_suite.py` 180/180 and `search_audit.py` 224/224.
No pull request is open.

1. **Finish going live**, in this order ("Going live the first time" in `docs/deployment/OPERATIONS.md` has the commands):
   - [ ] Trusted key made, and saved on the server, in GitHub and in Vercel
   - [ ] Backup secrets added in GitHub ("Setup" in `docs/deployment/BACKUPS.md`). Until then the daily Backup run fails
   - [ ] First Backup run is green, and its Hugging Face dataset is private
   - [ ] Server updated with `--migrate`; `/health` answers `"status":"ok"`
   - [ ] Nginx passes on the visitor's address (`X-Forwarded-For`); without it nobody is limited
   - [ ] First moderator added
   - [ ] API monitor run by hand: green, without "Visitor limits are off"
   - [ ] Both search suites run against the live API
2. **Check signed in on the live site.** Only tested with sample data so far: mark an episode, rate a drama, write and
   change a post, a private note, hours and badges on Account, share a list and stop sharing it, install as an app.
3. **Check on live pages**, because the TMDB key is only on Vercel: "Where to watch" on a drama page, and the birthday on
   an actor page (IU: 16 May 1993). Scripts get 429 from Vercel's security check, so this needs a real browser.
4. **Next work: #30** (security), starting with the package updates; its request limits and moderation are built. Then #29 (fan recommendations for "dramas like X").

### Production list: apply in this order

Plan each one first, then build it after approval. Tick it here when it is live.

All ten are planned (`docs/plans/PRODUCTION_PLAN.md`), built, tested and merged. 7 and 10 are live; the others wait for the
steps under "Start here". The integration tests, with a full backup and restore, pass on PostgreSQL 17 in GitHub. Never run
yet: the workflows Backup and API monitor, the deploy script on the real server, and the upload to Hugging Face.

Request limits per account: 10 posts an hour, 30 comments and 100 likes in 10 minutes. Per visitor: 60 searches a minute and 300
other requests. Doubling those two was considered and left: one address could then take most of the small server. Look at
the refused requests ("429s" in `scripts/latency_report.py`) after some weeks and decide from real numbers.

Known and left: somebody who deleted their account but still has a valid sign-in gets a server error when posting or
saving (401 would be right), and half an emoji in a note gives a server error. Both are older than these changes.

Do now:
- [ ] 1. Automated backups
- [ ] 2. Rate limiting
- [ ] 3. Compression
- [ ] 4. Database timeouts

Do next:
- [ ] 5. P95 latency monitoring
- [ ] 6. Structured logging
- [x] 7. Integration tests
- [ ] 8. Server code rollback
- [ ] 9. Moderator role
- [x] 10. Page transitions

### Updating the server

After a merge: `bash ~/SeoulMate/scripts/deploy_server.sh` on the server (`--migrate` when it asks for it, `--rollback` to
undo). Details in `docs/deployment/OPERATIONS.md`.

Then run both suites above with
`SEOULMATE_API_URL=https://seoulmate.indiasouthcentral.cloudapp.azure.com` and `SEOULMATE_TRUSTED_KEY` set to the server's key;
without the key they run into the search limit. They only read, and can
run at the same time.

## The website (new in PRs #31 to #36)

- **Look:** the pages have the new design; the drama, actor and single-post pages kept their layout and only got additions. Shared styles for the newer pages are in `src/styles/screens.css` (paths here
  are in `frontend-web/`); phone rules are in `phone.css`.
- **Search:** suggestions while typing (`/suggest`), filters in the page address, "Show more", "Where to watch".
- **Home:** Continue watching, Surprise me, Drama of the day, Airing now, ready-made lists (`home-extras.tsx`).
- **Lists** (`/lists`): rules over the catalog in `src/lib/lists-server.ts`. "Airing now" goes by the catalog's dates, so
  the row empties without a catalog update.
- **Drama page:** WhatsApp and copy link, time to finish, more with the lead actor, private note (`drama-extras.tsx`).
- **Also:** `/compare`, `/play` (10 posters, then a score), `/list/<id>` (a shared list), birthdays and "Actors like X".
- **Account:** hours and badges come from `/me/watch-stats`. Notes and shared lists are in `backend/list_extras.py`.
- **Preview without a server:** build with `NEXT_PUBLIC_DATA_MODE=mock`; everything works on sample data, signed in.

Known limits:
- The "Drama of the day" and the game use about 150 well-known dramas (`getHomeDiscoveryServer`).
- "Coming soon" and "Top 10 this week" were left out: the catalog has no future release dates, and a weekly top
  10 needs enough active visitors to mean something.
- Home is about a third longer than before. If that is too long, move "Ready-made lists" to Discover.

Please check: the "male lead dies" and sad-ending lists in `backend/ranking/config/ending_priors.json` were written by hand.

## Issue #4 (18 search faults): closed, all done and live

| Item | Status |
|---|---|
| 1. Genre words that match nothing gave an empty page | Done and live (PR #19) |
| 2. One actor under two spellings | Done and live |
| 3 and 11. Years, decades and episode counts | Done and live (PR #20) |
| 17. Seasons crowding "like X", same writer | Done and live (PR #27). Other seasons still come first on purpose |
| 4. Words mistaken for titles | Done and live (PR #22) |
| 18. BL and webtoon data | Done and live (PR #27) |
| 5, 7, 8. "Without", "like X but Y", directors | Done and live (PR #23) |
| 6. Korean-script searches | Done and live (PR #24) |
| 9, 10, 12 to 16 | Done and live (PR #25) |

Known limits of the PR #27 fixes:
- 601 dramas have no writer in the dataset, so they never count as "same writer" and a writer search misses them.
- `actor_namesakes.json` and `writer_namesakes.json` are snapshots: run `scripts/find_namesakes.py` after a catalog release (it needs the
  scraper's saved pages and `lxml`).
- When a year has too few dramas on a topic, the rest of the list is other dramas of that year.
- "Reply 1988 but in a hospital" misses Hospital Playlist, which isn't tagged as set in a hospital.

## Other issues

- #17 (Vercel limits) is closed: `frontend-web/vercel.json` skips builds when the website didn't
  change (PR #18). The hourly usage alert can't be built, because Hobby has no usage data.
- #16 (hero poster WebP) is parked until the home page is reported or measured slow.

## Scores now (unchanged since search by writer, PR #28)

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
| pytest | 511 passed: 330, and 181 more with a PostgreSQL (`SEOULMATE_TEST_DATABASE_URL`) |

Full history and everything tried: `tests/reports/search_quality_2026-12-27.md`.

## How search works now (on by default)

- `recommend()` first works out what a search means: Korean is rewritten in English
  (`backend/korean.py`), then directors, things to leave out and the "but ..." of "like X but ..." are
  split off (`backend/query_parts.py`), then limits (`backend/query_limits.py`: years, episodes,
  rating, network, "underrated", "upcoming"). `debug=true` shows `translated`, `director`, `twist` and
  `query_limits`.
- Years, decades and episode counts in a search are limits (`backend/query_limits.py`). When
  nothing fits, `recommend()` leaves out part of the query and returns the closest dramas with
  `no_exact_match` (`fallback_plan` in `backend/app.py`); Discover labels them.
- Writers: `backend/catalog_facts.py`. Similar actors: `backend/similar_people.py`.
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

The "SeoulMate" cloud environment can reach the live API over HTTPS, but not log in to the server. It may also reach
`api.themoviedb.org`, but the TMDB key saved there is refused (401): it needs the long "API Read Access Token".
Migrations can be tried on a throwaway PostgreSQL 16 there (`/usr/lib/postgresql/16/bin`, `initdb -E UTF8`), with a stub
`auth` and `storage` schema.

## Next steps (after "Start here")

1. "romance" alone is read as the 2002 drama Romance and shows "Dramas like Romance".
2. On a computer, the "Tonight's match" title on the home page runs over the poster.
3. Weakest scores: held-out R@10 (34.5%) and similar dramas (36% / 49%). Both likely need a
   better-trained search model, which is best done on a GPU.
4. Reranker: only revisit with better training data. Version 2's combinations didn't help.
5. Similar dramas has only 15 test seeds; adding more would make its tuning more reliable.
