"""What every request passes through: logging, CORS, compression, limits, database errors, health.

Separate from app.py, which loads the search models, so the tests can run the same setup without them.
"""

import logging
import os
import subprocess
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from database import session as database
from latency import LATENCY, WINDOW_SECONDS
from rate_limit import LIMITER, RateLimitMiddleware, is_trusted, visitor
from request_log import RequestLogMiddleware

log = logging.getLogger("seoulmate.server")


def current_commit() -> str | None:
    """The commit this process started from; git pull alone does not change it."""
    try:
        found = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return found.stdout.strip() or None


def database_unavailable(_request: Request, error: Exception) -> JSONResponse:
    """A slow or unreachable database: say so quickly instead of hanging."""
    # The first line only: the rest repeats the SQL with its values.
    log.error("database unavailable", extra={"error": str(error).split("\n", 1)[0][:300]})
    return JSONResponse(
        {"detail": "The server is busy right now. Please try again in a moment."},
        status_code=503,
        headers={"Retry-After": "5"},
    )


def unusable_value(_request: Request, error: Exception) -> JSONResponse:
    """A value PostgreSQL can't hold, such as a NUL character or a number beyond 64 bits."""
    # Only the kind of error: its message can repeat the value.
    log.warning("unusable value", extra={"error": type(getattr(error, "orig", error)).__name__})
    return JSONResponse(
        {"detail": "Something in this request can't be used. Please check it and try again."}, status_code=422
    )


def set_up_server(app: FastAPI, origins: list[str]) -> None:
    # The last one added runs first: log > CORS > gzip > limits > the app.
    # Limits sit inside CORS, or the browser could not read the 429.
    LIMITER.enabled = os.getenv("SEOULMATE_RATE_LIMITS", "1") != "0"
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After", "X-Request-ID"],
    )
    app.add_middleware(RequestLogMiddleware)
    app.add_exception_handler(OperationalError, database_unavailable)
    app.add_exception_handler(PoolTimeoutError, database_unavailable)
    app.add_exception_handler(DataError, unusable_value)

    commit = current_commit()

    @app.get("/health", tags=["Server"])
    def health():
        """Is the API up, does the database answer, and which commit is running."""
        with database.SessionLocal() as session:
            session.execute(text("SELECT 1"))
        return {"status": "ok", "commit": commit}

    @app.get("/ops/latency", include_in_schema=False)
    def latency(request: Request):
        """Response times per route over the last hour. Needs the trusted key."""
        if not is_trusted(dict(request.scope["headers"])):
            raise HTTPException(status_code=404, detail="Not Found")
        # False when called from outside means that Nginx hides who is calling, so nobody is limited.
        limits_on = LIMITER.enabled and visitor(request.client and request.client.host) is not None
        return {"window_seconds": WINDOW_SECONDS, "visitor_limits": limits_on, "routes": LATENCY.summary()}
