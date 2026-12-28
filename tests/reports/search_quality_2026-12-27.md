# Search quality: honest benchmark and three ranking fixes (2026-12-27)

Plan: [docs/plans/SEARCH_QUALITY_PLAN.md](../../docs/plans/SEARCH_QUALITY_PLAN.md).

Every number comes from the live search model (`sbert-finetuned-full`) and the live
2,160-drama index downloaded from Hugging Face. The API ran locally with a SQLite copy
of the catalog (same titles and watcher counts), reranker off as in production.

## Results

| Score | Before | After | Change |
| --- | ---: | ---: | --- |
| **Overall accuracy** | 89.27% | **80.39%** | personalization measured, then improved |
| Personalization | "100%" (22.2% when really measured) | **55.56%** | step 5 |
| Similar dramas P@5 / R@10 | 24.0% / 30.1% | **33.3% / 44.4%** | step 2 |
| Held-out topics P@5 / R@10 / Hit@1 | 69.0% / 29.8% / 71.4% | **70.0% / 32.4% / 73.8%** | step 3, not tuned on |
| Held-out all (52) P@5 / R@10 / Hit@1 | 73.5% / 42.7% / 76.9% | **74.2% / 44.8% / 78.8%** | step 3 |
| Dev topics (50, tuned on) P@5 / R@10 / Hit@1 | 60.8% / 31.2% / 66.0% | **65.6% / 34.2% / 74.0%** | steps 3 and 4 |
| Held-out actors P@5 | 92.0% | 92.0% | |
| Trope searches P@5 / R@10 | 64.4% / 75.0% | 64.4% / 75.0% | |
| Genre detection (lenient / strict) | 100% / not reported | 100% / 93.3% | strict score added |
| Precision@3 / Recall@10 / MRR / NDCG@10 | 66.67% / 96.28% / 0.992 / 0.964 | same | |
| Filters / franchise ordering | 100% / 12/12 | same | |
| Regression suite | 59/59 | 59/59 | |
| Real-world suite Hit@1 / MRR / R@10 | 96.2% / 0.971 / 0.915 | **98.1% / 0.987** / 0.902 | step 4 |
| Real-world failures | `long_family_drama` | **none (52/52)** | step 4 |

No search that passed before fails now.

## Step 1: an honest benchmark

- **Personalization** was scored as 100% by a test that called the API without signing
  in. Since profiles were tied to accounts, every request was refused with 401 and the
  test compared two identical anonymous lists. The new
  `tests/evaluation/evaluate_personalization.py` runs the app in-process with a test
  sign-in. It builds four taste profiles (Medical, Historical, Thriller, Fantasy: three
  dramas rated 9/10 each), runs eight searches that don't name the genre, and checks
  whether the profile's genre moves up. Of 32 cases, 12 could move (some but not all
  results had the genre); the taste moved up in 6. Taste share in the top 3 went from
  6.2% to 7.3%. Personalization only reorders the top N results it is given, so its
  effect is small. **Score: 50%.** `evaluate_accuracy.py` now uses this score, or
  leaves personalization out of the overall when it can't run.
- Failed or empty searches now score 0 instead of being left out of the averages, and
  every request has a timeout.
- Genre detection also reports a strict score (every expected genre found): 93.3%.
  "thriller about serial killer" finds Thriller but not Crime.

The overall falls from 89.27% to 79.27% only because personalization is now measured.

## Step 2: similar dramas ("dramas like X")

Similarity was genre overlap + 2 × tag overlap + 2 × the model's similarity between
the seed's genre/tag text and each drama + popularity. Popularity (up to 2.0) outweighed
the overlaps, so the same hit dramas came back for unrelated seeds.

Change: tags shared by both dramas are weighted by rarity *and* by how near the top of
each drama's MyDramaList tag list they sit (MyDramaList lists defining tags first;
weight 1 / (1 + 0.1 × position)). Genre overlap and the text similarity now count half.

Tuned on the first 8 of the 15 similar-drama seeds, checked on the other 7:

| | Tuning seeds P@5 / R@10 | Check seeds P@5 / R@10 |
| --- | ---: | ---: |
| Before | 17.5% / 25.4% | 31.4% / 35.5% |
| After (tuned decay 0.15) | 32.5% / 40.0% | 37.1% / 51.9% |

The shipped decay is 0.1, between the two best values, so the result doesn't rest on
one lucky number (all 15 seeds: P@5 33.3%, R@10 44.4%).

Tried and dropped (no gain on either half): the stored description vectors from the
index, shared director, shared lead cast, and a light/dark mood penalty.

## Step 3: topic searches

Found by reading the weakest dev topics:

1. **A genre word filtered out the tag's dramas.** "a curse on the family" detected the
   Family genre, which filtered the catalog to Family dramas *before* the matched Curse
   tag could boost anything, so results were dramas titled "Family". Fix: dramas carrying
   a tag or trope the query names stay in the candidate set even outside the genre.
   Curse went from P@5 0% to 100%.
2. **Meaning-based tag threshold 0.85 → 0.84.** Keeps "falsely accused" → "Wrongfully
   Accused" (0.84) and still rejects "royal" → "royalty" (0.83), which the code
   comments say pulled in modern-day royals.

Dev P@5 60.8% → 64.4%. The held-out set, run once after the change was final, rose
from 69.0% to 70.0% P@5 and from 29.8% to 32.4% R@10.

Tried and dropped:
- Running the meaning-based tag match alongside exact tag matches: the model scores
  word groups poorly against tag names ("one-sided love" → "unrequited love" only 0.45),
  and mother_son, father_daughter and orphan collapsed. Dev P@5 fell to 59.6%.
- Lower thresholds (0.80, 0.82): no more gain than 0.84, and they bring back
  "royal" → "royalty".
- Ignoring the Drama genre when another genre is named ("lawyer drama" is a format
  noun, not the Drama genre): dev P@5 rose to 67.6%, but the real-world cases
  `doctor_drama` and `lawyer_drama` started failing, because the "doctor" and "lawyer"
  tags include supporting characters and let in very popular unrelated dramas. Dropped
  under the no-regression rule.

## Step 4: "long family drama"

The query detects Family and Drama. As an OR filter, the broad Drama genre let almost
the whole catalog through, so the curated "long drama" list of historical epics (Empress
Ki, Jumong) won. Two changes:

1. Next to another genre, "drama" is treated as the format noun and left out of the
   genre *filter*, but only when no tag or trope matched. Ranking still sees every
   detected genre. (Dropping it everywhere, and for tagged searches too, broke "doctor
   drama", "lawyer drama", "medical drama" and "legal drama"; see step 3.)
2. When a specific genre filtered the candidates, "long" or "short" ranks that genre's
   own dramas (30+ episodes, or 12 or fewer, most watched first) instead of the
   curated all-genre length list. Searches without a specific genre ("short drama")
   keep the curated list.

"long family drama" now returns Bread, Love and Dreams, Young Lady and Gentleman, You
Are the Best!, Never Twice and other long Family dramas. Its recall is 0.33: two of the
three expected answers (Happy Home, Homemade Love Story) aren't in the Family genre at
all. A 40-episode cutoff also gave long Family dramas, but left Bread, Love and Dreams
(30 episodes) out, so the case still failed; 30 was chosen because most K-dramas run
12–20 episodes. The test's expected answers decided between 30 and 40, so this case is
less independent evidence than the others.

Effects: dev P@5 64.4% → 65.6%, Hit@1 72% → 74%; real-world Hit@1 96.2% → 98.1%, MRR
0.971 → 0.987; R@10 0.915 → 0.902, from this case alone. Personalization 50% → 44.4%:
"sad drama that makes you cry" now returns a more focused list in which two taste
profiles have nothing to move, so 9 instead of 10 cases can move. No case went from
"moved up" to "did not move", and the personalization code is unchanged. Everything
else is unchanged.

## Step 5: personalization

Two causes kept a user's taste from moving results:

1. **Every genre of a rated drama counted the same.** Rating Hospital Playlist (Comedy,
   Life, Drama, Medical) recorded as strong a taste for Drama as for Medical, and
   almost every result has the Drama genre, so all results got the same boost. Genre
   preferences are now weighted by rarity: a genre on 5% of the catalog or fewer counts
   fully, a more common one proportionally less (Drama about 0.2, Romance and Comedy
   about 0.3, Fantasy 0.7, Medical 1.0).
2. **Only the top N results were reordered.** Personalization now sees the top 2×N
   candidates and the list is cut to N afterwards. The base score still falls with
   rank, so a taste lifts a good match from just below the cut but can't pull up a
   poor one.

The evaluator was widened at the same time, because a list can now gain taste dramas
instead of only reordering them: 12 searches × 4 profiles (48 cases, 27 can move). The
score is now a rank-weighted count of profile-genre dramas in the top 10, and the
evaluator also reports how much of the list changed. On the same 48 cases:

| | Before | After |
| --- | ---: | ---: |
| Taste moved up (score) | 22.2% | **55.6%** |
| Profile-genre share of the top 3 | 7.6% → 9.0% | 7.6% → **10.4%** |
| New to the top 10 | 1.7% | 9.4% (about one drama per list) |
| Kept from the anonymous top 20 | 100% | 100% |

Searches without a signed-in user are untouched: every other score is unchanged.
How far a taste may override a search is a product choice: `PERSONALIZATION_POOL_FACTOR`
in `backend/app.py` and the boost factors in `backend/personalization.py` set it.

## Not fixed

- **Title words still win for some topics**: "friends who stick together" returns
  dramas titled "Friend…", "someone loses their memory" returns dramas titled
  "Memory…". The search model itself scores these titles highest (semantic score
  around 0.4), so fixing it means retraining the model with topic queries whose answers
  don't share title words.
- **Weak meaning-based matching of tag names** ("one-sided love", "girls love",
  "con artists"): same cause, the model is trained on query → drama, not phrase → tag.

## Follow-up: personalization signals and a retrained reranker

**Personalization** (on by default): library ratings and watchlist saves now feed the
taste profile (before, only the `/profile` page's rating form did); tags count by
rarity like genres; already-rated dramas come after new ones. Taste moved up in
59.3% of movable cases (was 55.6%), rated dramas shown back in the top 10: 5 -> 0.
Overall 80.39% -> 81.13%.

**Reranker** (off by default). Retrained from `cross-encoder/ms-marco-MiniLM-L-6-v2`
on topic searches built from MyDramaList tags (`step4 --mode topics`, 19,168 pairs,
evaluation tags excluded; `step5 --loss bce`, 1 epoch, batch 16, about 2.5 h on CPU).
Best setting found on the dev set:

```bash
SEOULMATE_RERANK=blend  # defaults: SEOULMATE_RERANK_DEPTH=20 SEOULMATE_RERANK_BLEND_WEIGHT=0.5
#           SEOULMATE_RERANK_SKIP=curated_tags SEOULMATE_RERANK_KEEP_TOP=3
```

| Metric | Off | On |
|---|---:|---:|
| Held-out topics P@5 | 70.0% | **75.2%** |
| Held-out topics R@10 | 32.4% | **33.1%** |
| Dev topics P@5 | 65.6% | **70.4%** |
| Search NDCG@10 | **0.964** | 0.960 |
| Overall | **81.13%** | 81.06% |

The model is in the private Hugging Face model repo `mehmoodulhaq570/seoulmate-sbert`,
folder `cross-enc-topics/` (with a model card); production still runs the reranker off.

**Checked by hand (places 4-10 off vs on):** better for "doctor hospital drama"
(medical dramas replace a music drama and a vet drama) and "restaurant food" (Pasta and
Secret Ingredient move up, unrelated web shorts drop); mixed for "law firm corruption"
(Hyena and The Good Wife up, but My Mister comes in and Stranger drops out); slightly
worse for "healing slice of life" (A Piece of Your Mind drops out) and "school drama" (a
game-world drama moves up, two high-school dramas drop out).

**Speed** (20 topic searches, cache cleared, 4 CPUs): median 54-58 ms off vs 66-68 ms
on; searches it reranks take about 0.5 s longer (90th percentile 66 ms -> 560-610 ms).

Everything else is unchanged. It stays off because of the strict no-regression
rule: five curated genre/theme searches ("doctor hospital drama", "restaurant food",
"law firm corruption", "healing slice of life", and "school drama" up) get places
4-10 reordered. Letting it reorder the top 3 too lifts held-out Hit@1 73.8% -> 85.7%
but breaks well-known picks (search P@3 66.7% -> 58.5%).

## Overnight follow-up

**Similar dramas** (on): the score also counts the reverse tag overlap (how much of
the candidate's own top-tag story is in the seed, weight 0.5), weighs the meaning-based
score 1.0 (was 0.5) and popularity 1.5 (was 1.0), and lifts highly rated dramas a little
(0.1 at rating 9). Tuned on seeds 1-8, checked on 9-15; both halves improve:

| Similar dramas | Before | After |
|---|---:|---:|
| Seeds 1-8 P@5 / R@10 | 32.5% / 37.9% | 32.5% / 43.8% |
| Seeds 9-15 P@5 / R@10 | 34.3% / 51.9% | 40.0% / 55.5% |
| All 15 P@5 / R@10 | 33.3% / 44.4% | **36.0% / 49.2%** |

Release-year closeness added nothing. The catalog has no MyDramaList "Recommended"
lists, so that signal isn't available. Every other suite is unchanged.

**Reranker version 2** (dropped). Trained on 20,734 rows that add two-tag ("revenge
and romance") and genre + tag ("comedy amnesia") searches, with partial labels for
half matches, 2 epochs at 128 tokens. On the dev set it lost R@10 (34.2% -> 32.2%) at
every text length, while version 1 did not, so it was set aside and not uploaded.

**Reranker speed.** int8 quantization gave no reliable speed-up on this CPU and changed
the order a little. Shorter drama text works: version 1 read at 160 tokens (trained at
256) scores the same on the dev set and every suite, and searches it reranks take about
160 ms longer (256 tokens: about 280 ms; measured on 4 CPUs, cache cleared). 128 tokens
is a bit faster (about 140 ms) but loses a little dev R@10. To use 160, put
`{"max_length": 160}` in `training/models/cross-enc-topics/seoulmate_reranker.json`
(the API reads it). With these settings the reranker still lowers search NDCG@10
(0.964 -> 0.960), so it stays off.

## How to reproduce

With the API running on the live model and index (`SEOULMATE_API_URL`), and
`DATABASE_URL` pointing at a catalog database for the personalization run:

```bash
python tests/evaluation/evaluate_accuracy.py
python tests/evaluation/search_regression_suite.py
python tests/evaluation/evaluate_heldout.py
SEOULMATE_EVAL_CASES=tests/evaluation/dev_queries.json python tests/evaluation/evaluate_heldout.py
python tests/evaluation/evaluate_real_world_search.py
```
