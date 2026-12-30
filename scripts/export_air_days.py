"""Save the weekdays recent dramas air on, for the website's calendar.

Reads "Aired On" from the saved MyDramaList pages and writes
frontend-web/src/data/air-days.json as "Title|year": [weekdays], 0 = Sunday.
Run it after a catalog release:

    python scripts/export_air_days.py            # dramas from last year on
    python scripts/export_air_days.py --check    # only test the parser
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "data" / "final" / "kdrama_dataset.csv"
PAGES = ROOT / "scrapers" / "DramaList_Scrapper" / "output" / "dramas_html"
OUT = ROOT / "frontend-web" / "src" / "data" / "air-days.json"
DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def air_days(page: str) -> list[int]:
    found = re.search(r"Aired On:\s*</b>\s*([^<]*)", page)
    names = [name.strip() for name in found.group(1).split(",")] if found else []
    return sorted({DAYS.index(name) for name in names if name in DAYS})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    assert air_days("<b>Aired On:</b> Saturday, Sunday</li>") == [0, 6]
    assert air_days("<b>Aired:</b> Dec 5, 2026</li>") == []
    if args.check:
        return

    first_year = dt.date.today().year - 1
    days, missing = {}, []
    with DATASET.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            year = re.search(r"\b(?:19|20)\d{2}\b", row["aired"])
            if not year or int(year[0]) < first_year:
                continue
            page = PAGES / f"{row['url'].rstrip('/').rsplit('/', 1)[-1]}.html"
            found = air_days(page.read_text(encoding="utf-8", errors="replace")) if page.exists() else []
            if found:
                days[f"{row['title']}|{year[0]}"] = found
            else:
                missing.append(f"{row['title']} ({row['aired']}){'' if page.exists() else ' - page not saved'}")

    lines = ",\n".join(f"{json.dumps(key, ensure_ascii=False)}: {json.dumps(value)}" for key, value in sorted(days.items()))
    OUT.write_text(f"{{\n{lines}\n}}\n", encoding="utf-8")
    print(f"{len(days)} dramas saved to {OUT.relative_to(ROOT)}; {len(missing)} without weekdays:")
    print("\n".join(missing))


if __name__ == "__main__":
    main()
