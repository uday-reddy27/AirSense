"""Hourly AQI history in SQLite (stdlib, no extra service).

Note: Render's free tier has an ephemeral disk, so history restarts empty after
a redeploy. Point HISTORY_DB at a persistent disk to keep it."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

KEEP_DAYS = 35
_lock = asyncio.Lock()


def _db_path() -> str:
    return os.getenv("HISTORY_DB", str(Path(__file__).resolve().parents[1] / "data" / "history.sqlite3"))


def _open(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path)


def _connect() -> sqlite3.Connection:
    """Open the history DB; if its folder is not writable (read-only app dir in a
    container, for example) fall back to the system temp dir instead of failing."""
    try:
        con = _open(_db_path())
    except (OSError, sqlite3.OperationalError):
        con = _open(str(Path(tempfile.gettempdir()) / "airsense" / "history.sqlite3"))
    con.execute("CREATE TABLE IF NOT EXISTS hourly (city_id TEXT NOT NULL, hour TEXT NOT NULL, aqi INTEGER NOT NULL, source TEXT, PRIMARY KEY (city_id, hour))")
    return con


def _hour(ts: datetime) -> str:
    return ts.replace(minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:00:00Z")


def _record(cities: list[dict], now: datetime) -> int:
    rows = [(c["id"], _hour(now), c["aqi"], c.get("source")) for c in cities if c.get("aqi") is not None and c.get("source") != "sample"]
    with _connect() as con:  # the same hour is overwritten with the latest value
        con.executemany("INSERT OR REPLACE INTO hourly VALUES (?,?,?,?)", rows)
        con.execute("DELETE FROM hourly WHERE hour < ?", (_hour(now - timedelta(days=KEEP_DAYS)),))
    return len(rows)


def _series(city_id: str, hours: int, now: datetime) -> list[dict]:
    with _connect() as con:
        cur = con.execute("SELECT hour, aqi FROM hourly WHERE city_id=? AND hour>=? ORDER BY hour", (city_id, _hour(now - timedelta(hours=hours))))
        return [{"t": h, "aqi": a} for h, a in cur]


def summarise(series: list[dict], now: datetime) -> dict:
    """Last 24 h average versus the same 24 h one week earlier."""
    def avg(lo: timedelta, hi: timedelta):
        vals = [p["aqi"] for p in series if _hour(now - lo) <= p["t"] < _hour(now - hi)]
        return round(sum(vals) / len(vals)) if len(vals) >= 6 else None

    cur, prev = avg(timedelta(hours=24), timedelta(0)), avg(timedelta(hours=192), timedelta(hours=168))
    return {"last_24h": cur, "week_ago_24h": prev, "change": (cur - prev) if cur is not None and prev is not None else None}


async def record(cities: list[dict], now: datetime | None = None) -> int:
    async with _lock:
        return await asyncio.to_thread(_record, cities, now or datetime.now(timezone.utc))


async def get(city_id: str, hours: int = 168, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    async with _lock:
        series = await asyncio.to_thread(_series, city_id, min(hours, KEEP_DAYS * 24), now)
    return {"series": series, "summary": summarise(series, now)}
