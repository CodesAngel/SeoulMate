"""Guest search logs are kept for 90 days, as the privacy page says."""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from analytics import drop_old_guest_lines

NOW = datetime(2027, 1, 30, 12)
ACCOUNT = "3f0c1f6e-1c0b-4c39-9f0e-0d6d5d4c3b2a"


def line(user_id, days_old, query):
    when = (NOW - timedelta(days=days_old)).isoformat()
    return json.dumps({"user_id": user_id, "timestamp": when, "query": query}) + "\n"


def test_only_old_guest_lines_go_also_from_the_rotated_file(tmp_path):
    log = tmp_path / "search_log.jsonl"
    kept = line("viewer_ab12", 89, "사랑") + line(ACCOUNT, 200, "account")
    for path in (log, tmp_path / "search_log.jsonl.1"):
        path.write_text(line("viewer_ab12", 91, "old") + kept + "{broken\n", encoding="utf-8")
    drop_old_guest_lines(log, NOW)
    assert log.read_text(encoding="utf-8") == kept
    assert (tmp_path / "search_log.jsonl.1").read_text(encoding="utf-8") == kept
    assert not list(tmp_path.glob("*.tmp"))
