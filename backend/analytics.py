"""
User Analytics Module for SeoulMate v4.0
=========================================
Phase 1 Enhancement: Click Tracking and User Interaction Logging

Features:
1. Track user interactions (clicks, searches, watchlist actions)
2. Log search queries and results
3. Store analytics data for future ML improvements
"""

import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Optional


logger = logging.getLogger("seoulmate.analytics")

# Analytics data files live beside the backend runtime code, independent of cwd.
BACKEND_DIR = Path(__file__).resolve().parent
ANALYTICS_DIR = BACKEND_DIR / "runtime_data" / "analytics"
ANALYTICS_DIR.mkdir(parents=True, exist_ok=True)

INTERACTIONS_FILE = ANALYTICS_DIR / "interactions.jsonl"  # JSONL for append efficiency
SEARCH_LOG_FILE = ANALYTICS_DIR / "search_log.jsonl"

# The API serves requests on a thread pool; every read-change-write of these files holds this lock.
ANALYTICS_LOCK = threading.Lock()

# Each log is capped; when one fills up it becomes "<name>.1" (replacing the older copy),
# so anonymous traffic can never fill the disk.
MAX_LOG_BYTES = int(os.getenv("SEOULMATE_ANALYTICS_MAX_BYTES", str(50 * 1024 * 1024)))


# The privacy page promises this for visitors without an account.
GUEST_LOG_DAYS = 90


def is_guest(user_id) -> bool:
    try:
        uuid.UUID(str(user_id))  # account ids are UUIDs
        return False
    except ValueError:
        return True


def drop_old_guest_lines(path: Path, now: datetime) -> None:
    """Remove guests' lines older than GUEST_LOG_DAYS from a log and its rotated copy."""
    oldest = (now - timedelta(days=GUEST_LOG_DAYS)).isoformat()

    def keep(line: str) -> bool:
        try:
            record = json.loads(line)
            return record["timestamp"] >= oldest or not is_guest(record["user_id"])
        except (ValueError, KeyError, TypeError):
            return False  # a broken line has no date to check later

    for log in (path, path.with_name(path.name + ".1")):
        with ANALYTICS_LOCK:
            if not log.exists():
                continue
            tmp_path = log.with_name(log.name + ".tmp")
            with open(log, encoding="utf-8") as old, open(tmp_path, "w", encoding="utf-8") as new:
                new.writelines(line for line in old if keep(line))
            os.replace(tmp_path, log)


def clean_logs_daily() -> None:
    """Runs for as long as the server does; app.py starts it in its own thread."""
    while True:
        for path in (SEARCH_LOG_FILE, INTERACTIONS_FILE):
            try:
                drop_old_guest_lines(path, datetime.utcnow())
            except OSError as error:
                logger.warning(f"cleaning {path.name} failed: {error}")
        time.sleep(24 * 60 * 60)


def append_jsonl(path: Path, record: Dict) -> None:
    """Append one JSON line, rotating the file first if it is over the cap."""
    line = json.dumps(record) + "\n"
    with ANALYTICS_LOCK:
        try:
            if path.stat().st_size + len(line) > MAX_LOG_BYTES:
                os.replace(path, path.with_name(path.name + ".1"))
        except FileNotFoundError:
            pass
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)


def write_text_atomic(path: Path, text: str) -> None:
    """Write to a temp file, then swap it in, so a crash never leaves half a file."""
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def write_json_atomic(path: Path, data) -> None:
    write_text_atomic(path, json.dumps(data, ensure_ascii=False, indent=2))


class AnalyticsTracker:
    """Tracks and logs user interactions for recommendation improvement"""

    def __init__(self):
        self.interactions_file = INTERACTIONS_FILE
        self.search_log_file = SEARCH_LOG_FILE

        # Ensure files exist
        self.interactions_file.touch(exist_ok=True)
        self.search_log_file.touch(exist_ok=True)

    def log_search(
        self,
        user_id: str,
        query: str,
        intent: str,
        results: List[str],
        filters: Dict,
        session_id: str,
    ) -> str:
        """
        Log a search query and its results

        Args:
            user_id: User identifier
            query: Search query
            intent: Detected intent from query analyzer
            results: List of drama titles returned
            filters: Applied filters (genre, rating, etc.)
            session_id: Session identifier

        Returns:
            search_id for tracking interactions
        """
        search_id = f"search_{datetime.utcnow().timestamp()}"

        search_data = {
            "search_id": search_id,
            "user_id": user_id,
            "query": query,
            "intent": intent,
            "results": results,
            "filters": filters,
            "session_id": session_id,
            "timestamp": datetime.utcnow().isoformat(),
            "result_count": len(results),
        }

        # Append to search log (JSONL format)
        append_jsonl(self.search_log_file, search_data)

        return search_id

    def log_interaction(
        self,
        user_id: str,
        drama_title: str,
        action: str,
        search_id: Optional[str] = None,
        position: Optional[int] = None,
        session_id: Optional[str] = None,
        metadata: Optional[Dict] = None,
    ):
        """
        Log user interaction with a drama

        Args:
            user_id: User identifier
            drama_title: Drama title
            action: Type of action (click, watchlist_add, watchlist_remove, rating, view_details)
            search_id: Related search ID (if from search results)
            position: Position in search results (1-indexed)
            session_id: Session identifier
            metadata: Additional metadata
        """
        interaction_data = {
            "user_id": user_id,
            "drama_title": drama_title,
            "action": action,
            "search_id": search_id,
            "position": position,
            "session_id": session_id,
            "timestamp": datetime.utcnow().isoformat(),
            "metadata": metadata or {},
        }

        # Append to interactions log
        append_jsonl(self.interactions_file, interaction_data)


# Singleton instance
_tracker = None


def get_tracker() -> AnalyticsTracker:
    """Get global analytics tracker instance"""
    global _tracker
    if _tracker is None:
        _tracker = AnalyticsTracker()
    return _tracker
