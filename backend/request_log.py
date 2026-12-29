"""Structured logging: one JSON object per line, and one line per request.

The request line never holds the query string, an address, an email or an account id:
only what is needed to find slow and failing routes.
"""

import json
import logging
import os
import re
import sys
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

from latency import LATENCY, route_key

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
access_log = logging.getLogger("seoulmate.request")
LIMITED = "seoulmate.limited"  # rate_limit.py puts the limit's name here when it refuses a request

# A caller may send its own id (letters, digits, - and _), so both logs show the same one.
VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
# uvicorn adds color_message: its own text again, with terminal colours.
_STANDARD_FIELDS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "color_message"}
# A caller can invent any method; each new one would be kept as a route of its own.
METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
        }
        request_id = request_id_var.get()
        if request_id:
            entry["request_id"] = request_id
        entry.update({k: v for k, v in vars(record).items() if k not in _STANDARD_FIELDS})
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


def setup_logging() -> None:
    """JSON to stderr, which systemd stores in the journal. SEOULMATE_LOG_FORMAT=text for reading by eye."""
    handler = logging.StreamHandler(sys.stderr)
    if os.getenv("SEOULMATE_LOG_FORMAT", "json") == "text":
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    else:
        handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    # The level applies to our own loggers; debug shows what each search did, including its text.
    logging.getLogger("seoulmate").setLevel(os.getenv("SEOULMATE_LOG_LEVEL", "INFO").upper())
    # uvicorn's own lines go through the same handler; its access log would repeat ours, with query strings.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # At INFO it also draws a progress bar for every search that it encodes.
    logging.getLogger("sentence_transformers").setLevel(logging.WARNING)


def route_template(scope) -> str:
    """"/community/posts/{post_id}", never the real path: ids and titles stay out of the log."""
    return getattr(scope.get("route"), "path", None) or "(no route)"


class RequestLogMiddleware:
    """Outermost middleware: times each request, logs it and adds X-Request-ID."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        sent = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        request_id = sent if VALID_REQUEST_ID.fullmatch(sent) else uuid.uuid4().hex[:16]
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500  # what the client gets when the app raises before answering

        async def send_with_id(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", [])
                message["headers"] = [*message["headers"], (b"x-request-id", request_id.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            logging.getLogger("seoulmate").exception("unhandled error")
            raise
        finally:
            ms = round((time.perf_counter() - started) * 1000, 1)
            method = scope["method"] if scope["method"] in METHODS else "OTHER"
            entry = {"method": method, "route": route_template(scope), "status": status, "ms": ms}
            if scope.get(LIMITED):  # refused before routing, so there is no route to name
                entry.update(route="(limited)", limit=scope[LIMITED])
            if method != "OPTIONS":
                LATENCY.add(route_key(entry), ms, status)
            access_log.log(logging.WARNING if status >= 500 else logging.INFO, "request", extra=entry)
            request_id_var.reset(token)
