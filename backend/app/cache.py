"""Tiny async TTL cache with stale-while-revalidate and request coalescing."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Awaitable, Callable, Generic, TypeVar

T = TypeVar("T")
FAIL_BACKOFF = 20.0  # seconds
log = logging.getLogger("airsense")


def redact(text: object) -> str:
    """Error messages can quote the request address, which may carry an API key."""
    return re.sub(r"((?:api[-_]?key|token|password)=)[^&\s'\"]+", r"\1***", str(text), flags=re.I)


class SwrCache(Generic[T]):
    """Serve fresh data inside ``ttl``; serve stale data (and refresh in the
    background) until ``stale_ttl``; concurrent callers share one fetch."""

    def __init__(self, loader: Callable[[], Awaitable[T]], ttl: float, stale_ttl: float):
        self._loader = loader
        self._ttl = ttl
        self._stale_ttl = stale_ttl
        self._value: T | None = None
        self._stamp = 0.0
        self._lock = asyncio.Lock()
        self._bg: asyncio.Task | None = None
        self._fail_at = 0.0
        self._fail: Exception | None = None

    @property
    def last_error(self) -> str | None:
        return f"{type(self._fail).__name__}: {redact(self._fail)}" if self._fail else None

    @property
    def age(self) -> float | None:
        return None if self._value is None else time.monotonic() - self._stamp

    @property
    def value(self) -> T | None:
        return self._value

    async def _refresh(self, force: bool = False) -> T:
        async with self._lock:
            # Another caller may have refreshed while we waited for the lock.
            if not force and self._value is not None and time.monotonic() - self._stamp < self._ttl:
                return self._value
            if self._value is None and self._fail and time.monotonic() - self._fail_at < FAIL_BACKOFF:
                raise self._fail  # upstream just failed; don't make every visitor wait again
            try:
                value = await self._loader()
            except Exception as exc:
                self._fail, self._fail_at = exc, time.monotonic()
                log.warning("data refresh failed: %s: %s", type(exc).__name__, redact(exc))
                raise
            self._fail = None
            self._value, self._stamp = value, time.monotonic()
            return value

    async def _background(self) -> None:
        try:
            await self._refresh()
        except Exception:  # keep serving stale data
            pass

    async def get(self) -> T:
        age = self.age
        if self._value is not None and age is not None:
            if age < self._ttl:
                return self._value
            if age < self._stale_ttl:
                if self._bg is None or self._bg.done():
                    self._bg = asyncio.create_task(self._background())
                return self._value
        return await self._refresh()

    async def warm(self, force: bool = False) -> None:
        try:
            await self._refresh(force)
        except Exception:
            pass
