# SeoulMate Training Pipeline

Trains the production SBERT embedding model, FAISS indices, cross-encoder reranker, and
learning-to-rank model. Run via `train_pipeline.py`, which orchestrates the numbered scripts in
`steps/`.

## Quick start

```bash
python train_pipeline.py              # interactive menu
python train_pipeline.py --mode full  # full pipeline, all steps
python train_pipeline.py --mode quick # generate data + rebuild index only, skip fine-tuning
python train_pipeline.py --mode build-index   # just one step
```

## Pipeline (in order)

| Step | Script | What it does |
| --- | --- | --- |
| 1 | `steps/step1_generate_training_data.py` | Generates K-drama specific training pairs/triplets from `data/final/kdrama_dataset.csv` |
| 2 | `steps/step2_fine_tune_sbert.py` | Fine-tunes SBERT on the generated training data |
| 3 | `steps/step3_build_index.py` | Builds the FAISS index + metadata from the fine-tuned model — this is what's actually deployed |
| 4 | `steps/step4_generate_reranker_data.py` | Generates labeled (query, doc, label) pairs for reranker training |
| 5 | `steps/step5_fine_tune_cross_encoder.py` | Fine-tunes the cross-encoder reranker |
| 6 | `steps/step6_train_ltr.py` | Trains the learning-to-rank model (run twice: `generate-data` then `train` mode) |

## Current production artifacts

What `backend/app.py` loads (via `TRAINING_DIR = training/`), as of 2026-10-01:

| Artifact | Path | Notes |
| --- | --- | --- |
| Bi-encoder | `models/sbert-finetuned-full/` | 768-dim embeddings |
| Reranker | `models/cross-enc-excellent/` | ~88 MB cross-encoder |
| FAISS index + metadata | `faiss_index/` | Built by step 3 from `data/final/kdrama_dataset.csv` — 2,130 dramas |
| Previous index (rollback) | `faiss_index.bak/` | Old 1,922-drama index; swap folder names to roll back |

### Which model folders are used

The backend and `scripts/update_catalog.py` choose models by one rule (`backend/model_paths.py`):

- **Bi-encoder:** `SEOULMATE_BI_ENCODER` if set; otherwise the model that built the index (from
  `faiss_index/build_info.json`, matched by folder name); otherwise `bi_encoder` in
  `models/active_models.json`; otherwise the first model folder, sorted, without "cross" in its name.
  Queries are always embedded with the model that built the index.
- **Cross-encoder:** `SEOULMATE_CROSS_ENCODER`, then `cross_encoder` in `models/active_models.json`,
  then the first folder with "cross" in its name.

`train_pipeline.py` records what it trains in `models/active_models.json`. `--mode full` trains
`models/sbert-kdrama-finetuned/` and builds the index with it, so the backend uses the new model
as soon as that index is live. `--mode fine-tune` alone only records the new model: run
`--mode build-index` next, which builds the index with the recorded model. A new reranker
(`models/cross-enc-finetuned/`) is recorded after `train-reranker` or a full run.

To pick up new data, only the index needs rebuilding (`--mode build-index`); the models don't need
retraining unless accuracy drops. Back up `faiss_index/` first — step 3 overwrites it in place —
and re-run `tests/evaluation/evaluate_accuracy.py` afterwards.

Step 3 also accepts `--data <csv>`, `--out-dir <folder>` and `--model <model folder>` (defaults
unchanged), and writes `build_info.json` (dataset hash, model, rows, dimension) next to the index.
`scripts/update_catalog.py` uses them to build into `faiss_index.candidate/`, check it, and only
then swap it in (old release kept in `faiss_index.prev/`), together with the PostgreSQL catalog
and poster uploads. Prefer that over rebuilding in place. Current score: **89.10%** (2,130 dramas, 2026-10-29; 87.05% on the earlier 2,081) on the expanded 61-search test set, exact title matching (full
comparison in `tests/reports/model_comparison_2026-09-30.md`). Re-checked on 2026-12-06 after the
title-typo fix (issue #7): 89.10% unchanged, held-out P@5 73.1% unchanged, regression suite 42/42.
Re-checked on 2026-12-19 after the per-word typo rule ("healing romance"): 89.10% unchanged,
trope P@5 66.7% / R@10 78.9%, held-out P@5 74.6%, regression suite 59/59.

## Standalone / future scripts (NOT called by `train_pipeline.py`)

These exist in `steps/` but aren't part of the numbered pipeline — kept for manual/ad-hoc use or
as a future upgrade path, not deleted:

- **`steps/future_multi_index_builder.py`** — a richer, multi-index FAISS builder (separate
  genre/actor/theme indices, full-dataframe metadata). This *used to be* `step3_build_index.py`
  before 2026-09-30, when it was swapped out: `backend/app.py` only ever loads a single
  `index.faiss` and has no code path to query separate per-genre/actor/theme indices, so adopting
  this script's output would need backend changes first — not a drop-in replacement.
- **`steps/standalone_fine_tune_sbert.py`** — a separate, simpler SBERT fine-tuner, distinct from
  `step2_fine_tune_sbert.py`.
- **`steps/standalone_eval_retrieval.py`** — a manual retrieval evaluation/debug tool (Recall@K,
  NDCG@K), not part of the pipeline.

## Notes

- All step scripts can be run individually — see each file's docstring for its own `--` flags.
- `train_pipeline.py`'s `SCRIPTS` dict maps its internal step keys to these file paths; if you
  rename a step script again, update that dict too.
