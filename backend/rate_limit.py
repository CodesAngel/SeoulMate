"""Request limits, per visitor (address) and per account.

Counts are kept in memory: the API is one process, and a restart may forget them.
Off until LIMITER.enabled is set, which backend/server.py does for the real API.
"""

import hmac
import ipaddress
import logging
import math
import os
import threading
import time
from collections import deque
from typing import NamedTuple

from fastapi import HTTPException
from starlette.responses import JSONResponse

from auth import AuthenticatedUser
from request_log import LIMITED

log = logging.getLogger("seoulmate.limits")

TRUSTED_HEADER = b"x-seoulmate-key"
MAX_KEYS = 20_000


class Limit(NamedTuple):
    count: int
    seconds: int


# What one address may do. Many people can share one (offices, mobile networks), so these sit
# far above what a person needs.
SEARCH = Limit(60, 60)
SUGGEST = Limit(50, 10)
OTHER = Limit(300, 60)
SEARCH_PATHS = {"/recommend", "/analyze"}
UNLIMITED_PATHS = {"/"}

# What one account may do.
ACCOUNT_LIMITS = {
    "post": Limit(10, 3600),
    "comment": Limit(30, 600),
    "like": Limit(100, 600),
    "report": Limit(20, 3600),
}


class RateLimiter:
    """Sliding window: at most `count` hits in any `seconds`."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.enabled = False
        self._hits: dict[tuple, deque] = {}
        self._lock = threading.Lock()

    def hit(self, key: tuple, limit: Limit) -> int:
        """Count one request. 0 when allowed, otherwise the seconds to wait. Refused requests don't count."""
        now = self.clock()
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                if len(self._hits) >= MAX_KEYS:
                    self._make_room(now)
                hits = self._hits[key] = deque()
            while hits and hits[0] <= now - limit.seconds:
                hits.popleft()
            if len(hits) >= limit.count:
                return max(1, math.ceil(hits[0] + limit.seconds - now))
            hits.append(now)
            return 0

    def _make_room(self, now: float) -> None:
        longest = max(limit.seconds for limit in (SEARCH, SUGGEST, OTHER, *ACCOUNT_LIMITS.values()))
        for key in [k for k, hits in self._hits.items() if not hits or hits[-1] <= now - longest]:
            del self._hits[key]
        # Still full of recent keys: drop the ones that appeared first.
        for key in list(self._hits)[: max(0, len(self._hits) - MAX_KEYS + MAX_KEYS // 10)]:
            del self._hits[key]

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


LIMITER = RateLimiter()


def too_many(wait: int) -> str:
    when = f"{wait} second{'s' * (wait > 1)}" if wait < 90 else f"{math.ceil(wait / 60)} minutes"
    return f"That was a lot at once. Please try again in {when}."


def trusted_key() -> str:
    return os.getenv("SEOULMATE_TRUSTED_KEY", "")


def is_trusted(headers: dict[bytes, bytes]) -> bool:
    """Our own test suites, monitor and website server, by a shared key. Never true when no key is set."""
    key = trusted_key().encode()
    return bool(key) and hmac.compare_digest(headers.get(TRUSTED_HEADER, b""), key)


def visitor(address: str | None) -> str | None:
    """The address to count by, or None when it isn't a visitor's.

    A loopback address means Nginx did not pass on who is calling. Everybody would then share
    one count, so nobody is limited. One IPv6 home has a whole /64, so that is one visitor.
    """
    try:
        ip = ipaddress.ip_address(address or "")
    except ValueError:
        return None
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_loopback:
        return None
    if ip.version == 6:
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


class RateLimitMiddleware:
    """The per-visitor limits. Sits inside CORS, so a browser can read the 429."""

    def __init__(self, app, limiter: RateLimiter = LIMITER):
        self.app = app
        self.limiter = limiter
        self._warned = False

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or not self.limiter.enabled
            or scope["method"] == "OPTIONS"
            or scope["path"] in UNLIMITED_PATHS
            or is_trusted(dict(scope["headers"]))
        ):
            return await self.app(scope, receive, send)

        who = visitor((scope.get("client") or (None,))[0])
        if who is None:
            if not self._warned:
                self._warned = True
                log.warning(
                    "a request without a visitor's address was not limited: normal for a check on the server itself, "
                    "but Nginx must pass on the address of visitors (X-Forwarded-For)"
                )
            return await self.app(scope, receive, send)

        if scope["path"] in SEARCH_PATHS:
            group, limit = "search", SEARCH
        elif scope["path"] == "/suggest":
            group, limit = "suggest", SUGGEST
        else:
            group, limit = "other", OTHER
        wait = self.limiter.hit((group, who), limit)
        if wait:
            scope[LIMITED] = group
            response = JSONResponse(
                {"detail": too_many(wait)}, status_code=429, headers={"Retry-After": str(wait)}
            )
            return await response(scope, receive, send)
        await self.app(scope, receive, send)


def count_action(action: str, user: AuthenticatedUser) -> None:
    """Count one post, comment, like or report for this account; 429 when it has had too many.

    Called inside the route, after its checks, so an invalid post doesn't use one up.
    """
    if not LIMITER.enabled:
        return
    wait = LIMITER.hit((action, user.id), ACCOUNT_LIMITS[action])
    if wait:
        raise HTTPException(429, detail=too_many(wait), headers={"Retry-After": str(wait)})
