"""Copy the quiz pictures into the website, for the picture rounds of /play.

Reads quiz/labels.json and writes frontend-web/public/quiz/<random-looking name>.webp
and manifest.json. The rounds only show when that manifest exists. The folder is
gitignored, so the live site doesn't have them until it is committed on purpose.

    python scripts/build_quiz_pictures.py          # checked pictures ("active": true)
    python scripts/build_quiz_pictures.py --all    # every named picture, for a look on this PC
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
QUIZ = ROOT / "quiz"
DATASET = ROOT / "data" / "final" / "kdrama_dataset.csv"
OUT = ROOT / "frontend-web" / "public" / "quiz"
MAX_SIDE = 800


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="also pictures nobody has checked yet")
    args = parser.parse_args()

    with DATASET.open(encoding="utf-8-sig", newline="") as handle:
        aired: dict[str, list[str]] = {}
        for row in csv.DictReader(handle):
            aired.setdefault(row["title"], []).append(row["aired"])

    chosen = [
        entry for entry in json.loads((QUIZ / "labels.json").read_text(encoding="utf-8"))
        if entry["drama_title"] and (args.all or (entry["verified"] and entry["active"]))
    ]
    problems, pictures = [], []
    OUT.mkdir(parents=True, exist_ok=True)
    for entry in chosen:
        source, title = QUIZ / entry["file"], entry["drama_title"]
        if not source.is_file():
            problems.append(f"{entry['id']}: {entry['file']} is not there")
        elif title not in aired:
            problems.append(f"{entry['id']}: {title!r} is not in the catalog")
        elif len(aired[title]) > 1 and not entry.get("aired"):
            problems.append(f"{entry['id']}: {title!r} is in the catalog twice; add \"aired\" to the entry")
        else:
            # The file name must not give the answer away.
            name = f"{hashlib.sha256(source.read_bytes()).hexdigest()[:16]}.webp"
            with Image.open(source) as original:
                image = ImageOps.exif_transpose(original).convert("RGB")
                image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
                image.save(OUT / name, "WEBP", quality=80, method=6)
            pictures.append({
                "src": f"/quiz/{name}", "title": title,
                "aired": entry.get("aired") or aired[title][0], "kind": entry["category"],
            })

    used = {Path(picture["src"]).name for picture in pictures}
    for old in OUT.glob("*.webp"):
        if old.name not in used:
            old.unlink()
    (OUT / "manifest.json").write_text(json.dumps(pictures, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(pictures)} pictures of {len({p['title'] for p in pictures})} dramas in {OUT.relative_to(ROOT)}")
    print("\n".join(problems))


if __name__ == "__main__":
    main()
