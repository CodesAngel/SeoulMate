"""Keep file dates across the Hugging Face catalog memory (used by the GitHub workflow).

Downloaded files get today's date, but the scraper picks pages to refresh by file
age (step1_download_html) and re-extracts pages newer than its CSV (step2_extract_data).

    python scripts/memory_file_times.py save      # before uploading the memory
    python scripts/memory_file_times.py restore   # after downloading it
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMES = ROOT / "scrapers" / "DramaList_Scrapper" / "output" / "file_times.json"
FOLDERS = ["scrapers/DramaList_Scrapper", "data/final"]


def save():
    # Merge into the saved list: a job that downloaded only part of the memory keeps the other dates.
    times = json.loads(TIMES.read_text(encoding="utf-8")) if TIMES.is_file() else {}
    for folder in FOLDERS:
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and path != TIMES and "__pycache__" not in path.parts:
                times[path.relative_to(ROOT).as_posix()] = path.stat().st_mtime
    TIMES.write_text(json.dumps(times, sort_keys=True), encoding="utf-8")
    print(f"Saved dates of {len(times)} files to {TIMES.relative_to(ROOT)}")


def restore():
    if not TIMES.is_file():
        sys.exit(f"{TIMES} is missing; the scraper would see every page as new.")
    restored = 0
    for relative, mtime in json.loads(TIMES.read_text(encoding="utf-8")).items():
        path = ROOT / relative
        if path.is_file():
            os.utime(path, (mtime, mtime))
            restored += 1
    print(f"Restored dates of {restored} files")


if __name__ == "__main__":
    actions = {"save": save, "restore": restore}
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        sys.exit(__doc__)
    actions[sys.argv[1]]()
