# Search quality plan (December 2026)

> **Status (2026-12-27): done.** Results, what was tried and what is still weak:
> [tests/reports/search_quality_2026-12-27.md](../../tests/reports/search_quality_2026-12-27.md).

Goal: raise the weakest search scores without fooling the benchmark, and make the
benchmark itself honest. Work happens on branch `claude/keen-mendel-h8odiy`
(pull request CodesAngel/SeoulMate#12); every step is committed separately with its
numbers, so any step can be reverted on its own.

## Starting point (2026-12-27, live model and index)

| Score | Now | Notes |
| --- | ---: | --- |
| Similar dramas (non-curated) P@5 / R@10 | 24.0% / 30.1% | weakest score |
| Held-out topics P@5 / R@10 / Hit@1 | 69.0% / 29.8% / 71.4% | never tuned on, most honest score |
| Hard themes (tropes) P@5 / R@10 | 64.4% / 75.0% | |
| Real-world suite | 51/52 | `long_family_drama` fails |
| Personalization | "100%" | not measured: the test never signs in |
| Genre detection | "100%" | half the expected genres counts as a pass |
| Overall | 89.27% | 20% of it is the unmeasured personalization |
| Regression suite / P@3 / R@10 / MRR | 59/59 / 66.7% / 96.3% / 0.992 | keep these |

## Rules (so the numbers stay honest)

1. **The held-out set is never tuned on.** It is only run after a change is final, to
   check that a gain on the tuning sets carries over. No entry anywhere may be written
   from its queries or its expected answers.
2. **Tuning happens on a separate dev set** (new `tests/evaluation/dev_queries.json`,
   same format as the held-out file: answers come from MyDramaList tags and genres,
   on topics and wordings that are *not* in the held-out set).
3. **Similar dramas:** the 15 curated seeds are split in two. Weights are tuned on
   seeds 1–8 and a change is kept only if seeds 9–15 improve too (or stay level).
4. **Prefer general mechanisms over per-query entries.** A fix that only helps one
   test query is not worth keeping.
5. **No regressions:** the regression suite stays 59/59, the real-world suite does not
   lose a case, and P@3, R@10, MRR and the held-out actor scores don't drop by more
   than noise (one case).
6. Every evaluation runs against the live model and index, on the branch code, with
   the same local catalog copy. Before/after numbers are written to
   `tests/reports/search_quality_2026-12-27.md`.

## Step 0: measurement harness
- A script that starts the API on the working tree, runs the four suites
  (`evaluate_accuracy`, `search_regression_suite`, `evaluate_heldout`,
  `evaluate_real_world_search`, plus the new dev set), collects every metric into one
  JSON file, and stops the API. Each later step is judged by this output.

## Step 1: make the benchmark honest
1. **Personalization.** Measure it for real: build test taste profiles, sign in as
   their owner inside the evaluator (FastAPI test client with the same auth override
   the API tests use), and compare personalized and anonymous results for the same
   query. Score: the share of cases where the profile's genres move up *and* the
   results still match the query. If the models can't load in the evaluator's
   process, the score reports as "not measured" and the overall leaves it out,
   instead of claiming 100%.
2. **Evaluator correctness.**
   - A failed or empty request scores 0 instead of being skipped.
   - Every request has a timeout.
   - Fix the `NameError` when the rating request fails.
3. **Genre detection.** Report a strict score (all expected genres found) next to the
   current lenient one. The overall keeps its formula, so the old and new numbers can
   be compared; the report shows both.

Expected effect: the overall score will probably *drop*, because personalization stops
counting as a free 100%. That is the point of this step.

## Step 2: similar dramas (weakest: P@5 24%)
Today's similarity is IDF-weighted genre overlap + 2× keyword overlap + 2× the model's
similarity between the seed's *genre and keyword text* and each drama + a small
popularity prior. The plot and mood are never compared.

1. **Description similarity.** Add the cosine similarity between the seed's stored
   index vector (its full title, genre, description and cast text) and every other
   drama's vector. No new model or index is needed: the vectors are already in
   `index.faiss`, so this is one matrix product.
2. **Tag similarity on MyDramaList tags, IDF-weighted and position-weighted** (tags
   listed first describe the drama better; the tag-centrality code already does this
   for tropes).
3. **Cast and crew overlap** as a small bonus (same writer or director often means a
   similar tone).
4. **Mood check:** a light penalty when the seed and candidate disagree on dark or
   light genres (Thriller/Horror vs Comedy/Romance), so "Vincenzo" stops returning
   grim legal dramas.
5. Tune the few weights on seeds 1–8, check seeds 9–15, then check the real-world
   `title_similarity` cases and the regression suite.

## Step 3: topic searches (held-out topics R@10 29.8%, tropes P@5 64%)
Find out *why* the weak topics fail, using the dev set, and fix the mechanism:

1. **Word forms.** "politics" doesn't match the "political" genre and "siblings"
   doesn't match "Sibling Rivalry": add light stemming (shared stem, at least 5
   letters) to genre and tag-phrase matching.
2. **Tag matching coverage.** Today the query is matched to MyDramaList tags by exact
   alias lists (tropes), generic tag priors (tags on 5+ dramas) and, only when nothing
   else matched, the model's similarity between query words and tag names (cosine at
   least 0.85). Measure on the dev set:
   - letting the semantic tag match run alongside the other matches
   - a lower threshold
   - matching whole query phrases as well as word groups
3. **Recall.** When a tag or genre match is confident, add every drama carrying it to
   the candidate pool (ranked by tag position and watchers), not only the dramas that
   semantic and keyword search already found. That is the main reason R@10 is
   low: the right dramas are never candidates.
4. **Long and short.** "long family drama": read "long" as a preference for many
   episodes inside the matched genre, not as a separate intent, and give Family a
   genre match.
5. Keep each change only if the dev set improves and nothing in the regression
   suite, tropes or real-world suite drops; then check the held-out set once.

## Step 4: report and hand-over
- `tests/reports/search_quality_2026-12-27.md`: before/after table for every metric,
  what each step changed, what was tried and dropped, and the held-out result.
- README and CHANGELOG updated with the new honest numbers.
- Everything pushed to the pull request; CI must stay green.

## Out of scope tonight
- Retraining the search model (needs a GPU and its own evaluation).
- Deploying anything: the pull request is not merged and nothing reaches the live site.
