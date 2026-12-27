"""
Model folder selection shared by the backend and the catalog release (backend/model_paths.py).
Run: .venv/Scripts/python.exe tests/test_model_paths.py  (also works under pytest)
"""

import json
import os
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import model_paths as mp


def make_models(root: Path, *names: str) -> Path:
    models = root / "models"
    for name in names:
        (models / name).mkdir(parents=True)
        (models / name / "config.json").write_text("{}")
    return models


def write_build_info(root: Path, model: str) -> Path:
    index = root / "faiss_index"
    index.mkdir()
    (index / "build_info.json").write_text(json.dumps({"model": model}))
    return index


def clean_env():
    for name in ("SEOULMATE_BI_ENCODER", "SEOULMATE_CROSS_ENCODER"):
        os.environ.pop(name, None)


def test_index_model_wins_over_sort_order():
    clean_env()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        models = make_models(root, "sbert-finetuned-full", "sbert-kdrama-finetuned")
        # Built on Windows: only the folder name has to match.
        index = write_build_info(root, r"D:\SeoulMate\training\models\sbert-kdrama-finetuned")
        chosen, _ = mp.select_bi_encoder(models, index)
        assert chosen.name == "sbert-kdrama-finetuned"


def test_active_models_file_then_sorted_fallback():
    clean_env()
    with tempfile.TemporaryDirectory() as tmp:
        models = make_models(Path(tmp), "cross-enc-excellent", "cross-enc-finetuned", "sbert-a", "sbert-b")
        assert mp.select_bi_encoder(models)[0].name == "sbert-a"
        assert mp.select_cross_encoder(models)[0].name == "cross-enc-excellent"
        mp.write_active_models(models, bi_encoder=str(models / "sbert-b"), cross_encoder="cross-enc-finetuned")
        assert mp.select_bi_encoder(models)[0].name == "sbert-b"
        assert mp.select_cross_encoder(models)[0].name == "cross-enc-finetuned"
        # A later write keeps the other choice.
        mp.write_active_models(models, bi_encoder="sbert-a")
        assert mp.read_active_models(models) == {"bi_encoder": "sbert-a", "cross_encoder": "cross-enc-finetuned"}


def test_missing_index_model_falls_through():
    clean_env()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        models = make_models(root, "sbert-a")
        index = write_build_info(root, "/home/runner/models/deleted-model")
        assert mp.select_bi_encoder(models, index)[0].name == "sbert-a"


def test_environment_override():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        models = make_models(root, "sbert-a", "sbert-b")
        index = write_build_info(root, "sbert-a")
        os.environ["SEOULMATE_BI_ENCODER"] = "sbert-b"
        try:
            assert mp.select_bi_encoder(models, index)[0].name == "sbert-b"
            os.environ["SEOULMATE_BI_ENCODER"] = "no-such-model"
            try:
                mp.select_bi_encoder(models, index)
                raise AssertionError("expected an error for a missing folder")
            except RuntimeError:
                pass
        finally:
            clean_env()


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print(f"PASS {name}")
