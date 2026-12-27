"""Which model folders under training/models the search uses.

One rule for the backend (app.py) and the catalog release (scripts/update_catalog.py),
so a newly trained model is picked up on purpose and the query encoder always
matches the index.

Bi-encoder (embeds queries; must be the model that built the FAISS index):
  1. SEOULMATE_BI_ENCODER: a folder name under training/models, or a path
  2. the model recorded in the index's build_info.json, if that folder is here
  3. "bi_encoder" in training/models/active_models.json (written by train_pipeline.py)
  4. the first model folder, sorted, without "cross" in its name (the old rule)

Cross-encoder (optional reranker):
  1. SEOULMATE_CROSS_ENCODER
  2. "cross_encoder" in training/models/active_models.json
  3. the first model folder, sorted, with "cross" in its name

No heavy imports here: this module is imported by scripts as well.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

ACTIVE_MODELS_FILE = "active_models.json"


def folder_name(path: str | os.PathLike) -> str:
    """Last part of a path written on Windows (D:\\...) or Linux (/home/...)."""
    return re.split(r"[\\/]", str(path).rstrip("\\/"))[-1]


def model_folders(model_dir: str | os.PathLike) -> list[str]:
    """Sorted names of SentenceTransformer/transformers folders (they have a config.json)."""
    model_dir = Path(model_dir)
    if not model_dir.is_dir():
        return []
    return sorted(
        name
        for name in os.listdir(model_dir)
        if not name.startswith(".") and (model_dir / name / "config.json").is_file()
    )


def read_active_models(model_dir: str | os.PathLike) -> dict:
    path = Path(model_dir) / ACTIVE_MODELS_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_active_models(model_dir: str | os.PathLike, **choices: str) -> Path:
    """Record the chosen folders (by name), keeping choices not given here."""
    model_dir = Path(model_dir)
    data = read_active_models(model_dir)
    for key, value in choices.items():
        if value:
            data[key] = folder_name(value)
    path = model_dir / ACTIVE_MODELS_FILE
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def _resolve(model_dir: Path, value: str | None) -> Path | None:
    """A folder name under model_dir, or a path to a model folder; None if it isn't one."""
    if not value:
        return None
    for candidate in (Path(value), model_dir / folder_name(value)):
        if (candidate / "config.json").is_file():
            return candidate
    return None


def index_model_name(index_dir: str | os.PathLike | None) -> str | None:
    """Folder name of the model that built the index, from its build_info.json."""
    if not index_dir:
        return None
    try:
        info = json.loads((Path(index_dir) / "build_info.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None
    model = info.get("model") if isinstance(info, dict) else None
    return folder_name(model) if model else None


def select_bi_encoder(
    model_dir: str | os.PathLike, index_dir: str | os.PathLike | None = None
) -> tuple[Path | None, str]:
    """(model folder, why it was chosen). The folder is None when there is none."""
    model_dir = Path(model_dir)
    env_value = os.environ.get("SEOULMATE_BI_ENCODER")
    if env_value:
        chosen = _resolve(model_dir, env_value)
        if chosen is None:
            raise RuntimeError(f"SEOULMATE_BI_ENCODER is not a model folder: {env_value}")
        return chosen, "SEOULMATE_BI_ENCODER"
    built_with = _resolve(model_dir, index_model_name(index_dir))
    if built_with is not None:
        return built_with, "the model that built the index (build_info.json)"
    active = _resolve(model_dir, read_active_models(model_dir).get("bi_encoder"))
    if active is not None:
        return active, ACTIVE_MODELS_FILE
    bi_encoders = [name for name in model_folders(model_dir) if "cross" not in name.lower()]
    if bi_encoders:
        return model_dir / bi_encoders[0], "first model folder (sorted)"
    return None, "no model folder"


def select_cross_encoder(model_dir: str | os.PathLike) -> tuple[Path | None, str]:
    model_dir = Path(model_dir)
    env_value = os.environ.get("SEOULMATE_CROSS_ENCODER")
    if env_value:
        chosen = _resolve(model_dir, env_value)
        if chosen is None:
            raise RuntimeError(f"SEOULMATE_CROSS_ENCODER is not a model folder: {env_value}")
        return chosen, "SEOULMATE_CROSS_ENCODER"
    active = _resolve(model_dir, read_active_models(model_dir).get("cross_encoder"))
    if active is not None:
        return active, ACTIVE_MODELS_FILE
    cross = [name for name in model_folders(model_dir) if "cross" in name.lower()]
    if cross:
        return model_dir / cross[0], "first cross-encoder folder (sorted)"
    return None, "no cross-encoder folder"
