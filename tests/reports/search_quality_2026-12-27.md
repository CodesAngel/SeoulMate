# Search quality: honest benchmark and three ranking fixes (2026-12-27)

Plan: [docs/plans/SEARCH_QUALITY_PLAN.md](../../docs/plans/SEARCH_QUALITY_PLAN.md).

Every number comes from the live search model (`sbert-finetuned-full`) and the live
2,160-drama index downloaded from Hugging Face. The API ran locally with a SQLite copy
of the catalog (same titles and watcher counts), reranker off as in production.

## Results

| Score | Before | After | Change |
| --- | ---: | ---: | --- |
| **Overall accuracy** | 89.27% | **79.27%** | personalization now measured (see below) |
| Personalization | "100%" | 50.00% | was never measured |
| Similar dramas P@5 / R@10 | 24.0% / 30.1% | **33.3% / 44.4%** | step 2 |
| Held-out topics P@5 / R@10 / Hit@1 | 69.0% / 29.8% / 71.4% | **70.0% / 32.4% / 73.8%** | step 3, not tuned on |
| Held-out all (52) P@5 / R@10 / Hit@1 | 73.5% / 42.7% / 76.9% | **74.2% / 44.8% / 78.8%** | step 3 |
| Dev topics (50, tuned on) P@5 / R@10 / Hit@1 | 60.8% / 31.2% / 66.0% | **64.4% / 34.0% / 72.0%** | step 3 |
| Held-out actors P@5 | 92.0% | 92.0% | |
| Trope searches P@5 / R@10 | 64.4% / 75.0% | 64.4% / 75.0% | |
| Genre detection (lenient / strict) | 100% / not reported | 100% / 93.3% | strict score added |
| Precision@3 / Recall@10 / MRR / NDCG@10 | 66.67% / 96.28% / 0.992 / 0.964 | same | |
| Filters / franchise ordering | 100% / 12/12 | same | |
| Regression suite | 59/59 | 59/59 | |
| Real-world suite Hit@1 / MRR / R@10 | 96.2% / 0.971 / 0.915 | same | |
| Real-world failures | `long_family_drama` | `long_family_drama` | see "Not fixed" |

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

## Not fixed

- **`long_family_drama`** ("long family drama"): the analyzer reports Family and Drama,
  and the Drama genre lets almost the whole catalog through, so the curated "long drama"
  list of historical epics wins. The fix is the dropped Drama change above, which first
  needs the "doctor"/"lawyer" tag noise solved.
- **Title words still win for some topics**: "friends who stick together" returns
  dramas titled "Friend…", "someone loses their memory" returns dramas titled
  "Memory…". The search model itself scores these titles highest (semantic score
  around 0.4), so fixing it means retraining the model with topic queries whose answers
  don't share title words.
- **Weak meaning-based matching of tag names** ("one-sided love", "girls love",
  "con artists"): same cause, the model is trained on query → drama, not phrase → tag.
- **Personalization** moves results only a little and only within the top N it is
  given. Making it stronger is a product choice (how far a taste may override the
  search), so it is left as is; the score now shows it.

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
